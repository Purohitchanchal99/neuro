"""neuronox-kb command line."""
import argparse
import json
import shutil
import sys
import urllib.request
from datetime import date
from pathlib import Path

from . import catalog as cat
from . import db as dbm
from . import policy, registry, reports
from .api import serve
from .config import Settings
from .constants import CLINICAL_REVIEW_STATUSES
from .countries import all_plugins
from .downloader import USER_AGENT, Downloader, verify_all
from .errors import KnowledgeError
from .hashing import sha256_file
from .ingest import ingest_all, ingest_source
from .library import KnowledgeLibrary
from .schemas_gen import export_schemas

TRI = {"yes": True, "no": False, "unknown": None}


def _open(args):
    settings = Settings.from_env(args.home)
    return settings, dbm.connect(settings.db_path)


def _sync(settings, conn):
    _, entries = cat.load_validated(settings.catalog_path)
    return registry.sync_catalog(conn, entries)


def cmd_init(args):
    settings, conn = _open(args)
    s = _sync(settings, conn)
    print(f"DB ready at {settings.db_path}; catalog sync: {s}")
    return 0


def cmd_validate(args):
    settings = Settings.from_env(args.home)
    _, entries = cat.load_validated(settings.catalog_path)
    print(f"catalog valid: {len(entries)} sources")
    return 0


def cmd_list(args):
    settings, conn = _open(args)
    _sync(settings, conn)
    for s in registry.list_sources(conn):
        gate = policy.download_gate(s)
        if args.eligible and gate:
            continue
        print(f"{s['source_id']:<48} {s['country']:<7} {s['profession']:<22} tier={s['permission_status']:<10} "
              f"{'ELIGIBLE' if not gate else 'blocked'}")
        if args.why and gate:
            for g in gate:
                print(f"    - {g}")
    return 0


def cmd_status(args):
    settings, conn = _open(args)
    print(json.dumps(KnowledgeLibrary(conn, settings).stats(), indent=2))
    return 0


def _fetch_snapshot(settings, source_id, url):
    dest_dir = settings.evidence_dir / source_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{date.today().isoformat()}-licence-page.html"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        dest.write_bytes(resp.read())
    return dest


def cmd_licence_verify(args):
    settings = Settings.from_env(args.home)
    snap = args.snapshot_file
    if args.fetch:
        snap = _fetch_snapshot(settings, args.source_id, args.licence_url)
    if not snap:
        raise KnowledgeError("provide --fetch or --snapshot-file (a saved copy of the licence page is required evidence)")
    snap = Path(snap)
    dest_dir = settings.evidence_dir / args.source_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / snap.name
    if snap.resolve() != target.resolve():
        shutil.copyfile(snap, target)
    changes = {
        "permission_status": args.tier, "licence": args.licence_name, "licence_url": args.licence_url,
        "licence_verified": True, "licence_verified_by": args.verified_by,
        "verification_date": date.today().isoformat(), "licence_notes": args.notes,
        "licence_snapshot_path": str(target.relative_to(settings.home)), "licence_snapshot_sha256": sha256_file(target),
        "commercial_use_allowed": TRI[args.commercial], "AI_ingestion_allowed": TRI[args.ai],
        "redistribution_allowed": TRI[args.redistribution], "attribution_required": TRI[args.attribution],
    }
    if args.attribution_text:
        changes["attribution_text"] = args.attribution_text
    if args.download_url:
        changes["download_url"] = args.download_url
    cat.update_source(settings.catalog_path, args.source_id, changes)
    print(f"recorded licence verification for {args.source_id} (tier {args.tier}). "
          "This does NOT approve retrieval; source verification, download, ingestion and clinical review are still required.")
    return 0


def cmd_source_verify(args):
    settings = Settings.from_env(args.home)
    cat.update_source(settings.catalog_path, args.source_id, {"source_verified": True, "source_verified_by": args.by})
    print(f"source_verified recorded for {args.source_id}")
    return 0


def cmd_review(args):
    settings = Settings.from_env(args.home)
    changes = {"clinical_review_status": args.status, "clinical_reviewer": args.reviewer,
               "clinical_review_date": date.today().isoformat() if args.status == "reviewed" else None}
    if args.status != "reviewed":
        changes["approved_for_retrieval"] = False
    cat.update_source(settings.catalog_path, args.source_id, changes)
    print(f"clinical_review_status={args.status} for {args.source_id}")
    return 0


def cmd_approve(args):
    settings, conn = _open(args)
    _sync(settings, conn)
    src = registry.get_source(conn, args.source_id)
    blockers = policy.approval_gate(src)
    if src["ingestion_status"] != "ingested":
        blockers.append("document not downloaded+ingested yet")
    if blockers:
        print("cannot approve:\n  - " + "\n  - ".join(blockers))
        return 2
    cat.update_source(settings.catalog_path, args.source_id, {"approved_for_retrieval": True})
    _sync(settings, conn)
    print(f"{args.source_id} approved for retrieval")
    return 0


def cmd_revoke(args):
    settings, conn = _open(args)
    cat.update_source(settings.catalog_path, args.source_id, {"approved_for_retrieval": False})
    _sync(settings, conn)
    print(f"{args.source_id} retrieval approval revoked")
    return 0


def cmd_download(args):
    settings, conn = _open(args)
    _sync(settings, conn)
    dl = Downloader(settings, conn)
    if args.source_id:
        outcomes, blocked = [dl.download(args.source_id)], {}
    else:
        outcomes, blocked = dl.download_all_eligible()
    for sid, reasons in blocked.items():
        print(f"BLOCKED  {sid}: {'; '.join(reasons)}")
    for o in outcomes:
        print(f"{o.status.upper():<18} {o.source_id} {o.message}")
    if not outcomes:
        print("nothing eligible to download (no source has passed every licence/verification gate).")
    return 1 if any(o.status in ("failed", "checksum_mismatch", "invalid_file", "refused_overwrite") for o in outcomes) else 0


def cmd_verify_checksums(args):
    settings, conn = _open(args)
    results = verify_all(settings, conn)
    for sid, status, msg in results:
        print(f"{status.upper():<8} {sid} {msg}")
    if not results:
        print("no downloaded files to verify")
    return 0 if all(r[1] == "ok" for r in results) else 1


def cmd_ingest(args):
    settings, conn = _open(args)
    if args.source_id:
        outcomes = [ingest_source(settings, conn, args.source_id, args.reingest)]
    else:
        outcomes = ingest_all(settings, conn, args.reingest)
    for o in outcomes:
        print(f"{o.status.upper():<9} {o.source_id} {o.message}")
    if not outcomes:
        print("nothing to ingest")
    return 1 if any(o.status == "failed" for o in outcomes) else 0


def cmd_search(args):
    settings, conn = _open(args)
    res = KnowledgeLibrary(conn, settings).search(args.query, limit=args.limit)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


def cmd_serve(args):
    settings, conn = _open(args)
    serve(KnowledgeLibrary(conn, settings), args.host, args.port)
    return 0


def cmd_reports(args):
    settings, conn = _open(args)
    _sync(settings, conn)
    settings.docs_dir.mkdir(exist_ok=True)
    (settings.docs_dir / "LICENCE_AUDIT_REPORT.md").write_text(reports.licence_audit(conn, all_plugins()), encoding="utf-8")
    (settings.docs_dir / "SOURCE_CATALOGUE.md").write_text(reports.source_catalogue(conn), encoding="utf-8")
    registry.export_snapshot(conn, settings.home / "catalog" / "registry_snapshot.json")
    print("wrote docs/LICENCE_AUDIT_REPORT.md, docs/SOURCE_CATALOGUE.md, catalog/registry_snapshot.json")
    return 0


def cmd_schemas(args):
    settings = Settings.from_env(args.home)
    for p in export_schemas(settings.schemas_dir):
        print(f"wrote {p.relative_to(settings.home)}")
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="neuronox-kb", description="Neuronox Medical Knowledge Library")
    p.add_argument("--home", help="repository root (default: $NEURONOX_KB_HOME or current directory)")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="create DB and sync catalog").set_defaults(fn=cmd_init)
    sub.add_parser("validate", help="validate catalog").set_defaults(fn=cmd_validate)
    sp = sub.add_parser("list", help="list sources and download eligibility")
    sp.add_argument("--eligible", action="store_true")
    sp.add_argument("--why", action="store_true", help="show blockers")
    sp.set_defaults(fn=cmd_list)
    sub.add_parser("status", help="aggregate counts").set_defaults(fn=cmd_status)

    lic = sub.add_parser("licence-verify", help="record HUMAN licence verification (with evidence) in the catalog")
    lic.add_argument("source_id")
    lic.add_argument("--tier", required=True, choices=["A", "B"])
    lic.add_argument("--licence-name", required=True)
    lic.add_argument("--licence-url", required=True)
    lic.add_argument("--verified-by", required=True)
    lic.add_argument("--notes", required=True, help="what you checked and where (>=20 chars)")
    lic.add_argument("--commercial", required=True, choices=list(TRI))
    lic.add_argument("--ai", required=True, choices=list(TRI), help="AI ingestion / indexing permitted?")
    lic.add_argument("--redistribution", required=True, choices=list(TRI))
    lic.add_argument("--attribution", required=True, choices=list(TRI))
    lic.add_argument("--attribution-text")
    lic.add_argument("--download-url")
    g = lic.add_mutually_exclusive_group()
    g.add_argument("--fetch", action="store_true", help="download the licence page as evidence (needs internet)")
    g.add_argument("--snapshot-file", help="path to a saved copy of the licence page")
    lic.set_defaults(fn=cmd_licence_verify)

    sv = sub.add_parser("source-verify", help="record that the source identity/authenticity was verified")
    sv.add_argument("source_id")
    sv.add_argument("--by", required=True)
    sv.set_defaults(fn=cmd_source_verify)

    rv = sub.add_parser("review", help="record clinical review status")
    rv.add_argument("source_id")
    rv.add_argument("--status", required=True, choices=CLINICAL_REVIEW_STATUSES)
    rv.add_argument("--reviewer", required=True)
    rv.set_defaults(fn=cmd_review)

    for name, fn in (("approve", cmd_approve), ("revoke", cmd_revoke)):
        sp = sub.add_parser(name)
        sp.add_argument("source_id")
        sp.set_defaults(fn=fn)

    d = sub.add_parser("download", help="download ONLY gate-passing sources")
    d.add_argument("source_id", nargs="?")
    d.set_defaults(fn=cmd_download)
    sub.add_parser("verify-checksums", help="re-hash downloaded files").set_defaults(fn=cmd_verify_checksums)
    i = sub.add_parser("ingest", help="extract text of downloaded documents")
    i.add_argument("source_id", nargs="?")
    i.add_argument("--reingest", action="store_true")
    i.set_defaults(fn=cmd_ingest)
    s = sub.add_parser("search", help="search approved knowledge")
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=5)
    s.set_defaults(fn=cmd_search)
    sv2 = sub.add_parser("serve", help="run the read-only REST API")
    sv2.add_argument("--host", default="127.0.0.1")
    sv2.add_argument("--port", type=int, default=8780)
    sv2.set_defaults(fn=cmd_serve)
    sub.add_parser("reports", help="regenerate licence audit + catalogue reports").set_defaults(fn=cmd_reports)
    sub.add_parser("schemas", help="export JSON schemas to schemas/").set_defaults(fn=cmd_schemas)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except KnowledgeError as exc:
        print(f"error [{exc.code}]: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
