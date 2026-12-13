#!/usr/bin/env python3
"""One-command download + checksum verification + ingestion (run on an internet-enabled machine).

    python scripts/download_and_verify.py

Safe by construction: only sources that passed EVERY gate (tier A/B, licence verified with evidence,
explicit commercial + AI-ingestion permission, source verified, download_url present) are fetched.
Unverified candidates are listed as BLOCKED and never contacted. With the Phase 1 catalogue as shipped,
this will download nothing until a human records licence evidence via `neuronox-kb licence-verify`.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from neuronox_knowledge import catalog as cat  # noqa: E402
from neuronox_knowledge import db as dbm, registry, reports  # noqa: E402
from neuronox_knowledge.config import Settings  # noqa: E402
from neuronox_knowledge.countries import all_plugins  # noqa: E402
from neuronox_knowledge.downloader import Downloader, verify_all  # noqa: E402
from neuronox_knowledge.ingest import ingest_all  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--home", default=str(ROOT))
    ap.add_argument("--no-ingest", action="store_true", help="download and verify only")
    args = ap.parse_args()
    settings = Settings.from_env(args.home)
    conn = dbm.connect(settings.db_path)

    print("[1/5] validating catalogue and syncing registry")
    _, entries = cat.load_validated(settings.catalog_path)
    print("      ", registry.sync_catalog(conn, entries))

    print("[2/5] downloading gate-passing sources only")
    outcomes, blocked = Downloader(settings, conn).download_all_eligible()
    for sid, reasons in blocked.items():
        print(f"       BLOCKED {sid}: {reasons[0]}{' (+%d more)' % (len(reasons) - 1) if len(reasons) > 1 else ''}")
    for o in outcomes:
        print(f"       {o.status.upper():<18} {o.source_id} {o.message}")
    if not outcomes:
        print("       nothing eligible: no source has verified licence evidence yet (see docs/OPERATIONS.md)")

    print("[3/5] verifying checksums of downloaded files")
    results = verify_all(settings, conn)
    for sid, status, msg in results:
        print(f"       {status.upper():<8} {sid}")
    bad = [r for r in results if r[1] != "ok"]

    if not args.no_ingest:
        print("[4/5] ingesting downloaded documents")
        for o in ingest_all(settings, conn):
            print(f"       {o.status.upper():<9} {o.source_id} {o.message}")
    else:
        print("[4/5] ingestion skipped")

    print("[5/5] regenerating reports")
    (settings.docs_dir / "LICENCE_AUDIT_REPORT.md").write_text(reports.licence_audit(conn, all_plugins()), encoding="utf-8")
    (settings.docs_dir / "SOURCE_CATALOGUE.md").write_text(reports.source_catalogue(conn), encoding="utf-8")
    failed = [o for o in outcomes if o.status in ("failed", "checksum_mismatch", "invalid_file", "refused_overwrite")]
    print(f"done: {len(outcomes)} attempted, {len(failed)} failed, {len(bad)} checksum problems")
    return 1 if (failed or bad) else 0


if __name__ == "__main__":
    sys.exit(main())
