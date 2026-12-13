"""Curated source registry for Neuronox's knowledge repository.

A document is indexed only after commercial-use rights are explicitly marked `yes`,
AI/LLM ingestion permission is explicitly `granted`, and a reviewer marks it `approved`.
Registration alone never grants permission.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KNOWLEDGE_DIR = (ROOT / "knowledge").resolve()
REGISTRY_PATH = KNOWLEDGE_DIR / "sources.json"
ALLOWED_COMMERCIAL = {"yes", "no", "permission_required", "unknown"}
ALLOWED_REVIEW = {"pending", "approved", "rejected"}
ALLOWED_AI_INGESTION = {"granted", "denied", "permission_required", "unknown"}
SUPPORTED = {".txt", ".md", ".pdf", ".jpg", ".jpeg", ".png"}


class RegistryError(ValueError):
    pass


def _safe_file(value: str) -> Path:
    path = (KNOWLEDGE_DIR / value).resolve()
    if path == KNOWLEDGE_DIR or KNOWLEDGE_DIR not in path.parents:
        raise RegistryError("File must be inside the knowledge/ directory.")
    if path.suffix.lower() not in SUPPORTED:
        raise RegistryError("Unsupported source file type.")
    if not path.is_file():
        raise RegistryError(f"Source file does not exist: {value}")
    return path


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load_registry(path: Path | str = REGISTRY_PATH) -> dict:
    path = Path(path)
    if not path.exists():
        return {"schema_version": 1, "sources": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegistryError("Source registry is unreadable or invalid JSON.") from exc
    if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("sources"), list):
        raise RegistryError("Unsupported source registry format.")
    return data


def save_registry(data: dict, path: Path | str = REGISTRY_PATH) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".sources-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def register_source(file: str, *, title: str, publisher: str = "", jurisdiction: str = "India",
                    specialty: str = "general", edition: str = "", publication_date: str = "",
                    licence_name: str = "", licence_url: str = "", commercial_use: str = "unknown",
                    ai_ingestion_permission: str = "unknown", permission_reference: str = "", attribution: str = "", reviewer: str = "",
                    review_status: str = "pending", review_date: str = "", effective_date: str = "",
                    registry_path: Path | str = REGISTRY_PATH) -> dict:
    if commercial_use not in ALLOWED_COMMERCIAL:
        raise RegistryError("commercial_use must be yes, no, permission_required, or unknown.")
    if review_status not in ALLOWED_REVIEW:
        raise RegistryError("review_status must be pending, approved, or rejected.")
    if ai_ingestion_permission not in ALLOWED_AI_INGESTION:
        raise RegistryError("ai_ingestion_permission must be granted, denied, permission_required, or unknown.")
    if review_status != "pending":
        raise RegistryError("New or updated documents must start as pending. Use the separate review command after checking the exact document version.")
    if not title.strip():
        raise RegistryError("A source title is required.")
    path = _safe_file(file)
    rel = path.relative_to(KNOWLEDGE_DIR).as_posix()
    digest = _sha256(path)
    data = load_registry(registry_path)
    existing = next((x for x in data["sources"] if x.get("file") == rel), None)
    record = {
        "source_id": existing.get("source_id") if existing else str(uuid.uuid4()),
        "file": rel, "title": title.strip(), "publisher": publisher.strip(),
        "jurisdiction": jurisdiction.strip(), "specialty": specialty.strip(),
        "edition": edition.strip(), "publication_date": publication_date.strip(),
        "licence_name": licence_name.strip(), "licence_url": licence_url.strip(),
        "commercial_use": commercial_use, "ai_ingestion_permission": ai_ingestion_permission,
        "permission_reference": permission_reference.strip(),
        "attribution": attribution.strip(), "reviewer": "",
        "review_status": "pending", "review_date": "",
        "effective_date": effective_date.strip(), "sha256": digest,
        "registered_at": existing.get("registered_at", time.time()) if existing else time.time(),
        "updated_at": time.time(), "version": (existing.get("version", 0) + (existing.get("sha256") != digest)) if existing else 1,
    }
    if existing:
        data["sources"].remove(existing)
    data["sources"].append(record)
    save_registry(data, registry_path)
    return record


def update_review(file: str, status: str, reviewer: str, review_date: str = "", registry_path: Path | str = REGISTRY_PATH) -> dict:
    if status not in ALLOWED_REVIEW:
        raise RegistryError("review status must be pending, approved, or rejected.")
    if not reviewer.strip():
        raise RegistryError("A named reviewer is required for every review decision.")
    path = _safe_file(file)
    rel = path.relative_to(KNOWLEDGE_DIR).as_posix()
    data = load_registry(registry_path)
    record = next((x for x in data["sources"] if x.get("file") == rel), None)
    if not record:
        raise RegistryError("Register this source before changing its review status.")
    if status == "approved":
        if record.get("commercial_use") != "yes":
            raise RegistryError("Cannot approve: commercial-use rights are not confirmed as yes.")
        if record.get("ai_ingestion_permission") != "granted":
            raise RegistryError("Cannot approve: explicit permission for AI/LLM ingestion is not confirmed as granted.")
        if not (record.get("licence_name") or record.get("permission_reference")) or not (record.get("licence_url") or record.get("permission_reference")):
            raise RegistryError("Cannot approve without licence evidence or written-permission reference.")
    record.update({"review_status": status, "reviewer": reviewer.strip(),
                   "review_date": review_date.strip() or time.strftime("%Y-%m-%d"), "updated_at": time.time()})
    save_registry(data, registry_path)
    return record


def eligible_sources(registry_path: Path | str = REGISTRY_PATH) -> dict[str, dict]:
    data = load_registry(registry_path)
    eligible = {}
    for item in data["sources"]:
        if (item.get("review_status") == "approved" and item.get("commercial_use") == "yes"
                and item.get("ai_ingestion_permission") == "granted"):
            try:
                p = _safe_file(item["file"])
            except (RegistryError, KeyError):
                continue
            # A changed file must be re-registered and reviewed before ingestion.
            if _sha256(p) == item.get("sha256"):
                eligible[item["file"]] = item
    return eligible


def main():
    p = argparse.ArgumentParser(description="Manage Neuronox's source rights and clinical-review registry.")
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("register", help="Register a file; default is not approved for ingestion.")
    r.add_argument("--file", required=True, help="Path relative to knowledge/")
    r.add_argument("--title", required=True); r.add_argument("--publisher", default="")
    r.add_argument("--jurisdiction", default="India"); r.add_argument("--specialty", default="general")
    r.add_argument("--edition", default=""); r.add_argument("--publication-date", default="")
    r.add_argument("--licence-name", default=""); r.add_argument("--licence-url", default="")
    r.add_argument("--commercial-use", choices=sorted(ALLOWED_COMMERCIAL), default="unknown")
    r.add_argument("--ai-ingestion-permission", choices=sorted(ALLOWED_AI_INGESTION), default="unknown",
                   help="Explicit permission for AI/LLM ingestion; do not infer from free access or CC licence alone.")
    r.add_argument("--permission-reference", default=""); r.add_argument("--attribution", default="")
    r.add_argument("--reviewer", default=""); r.add_argument("--review-status", choices=sorted(ALLOWED_REVIEW), default="pending")
    r.add_argument("--review-date", default=""); r.add_argument("--effective-date", default="")
    a = sub.add_parser("review", help="Change clinical review status after rights are confirmed.")
    a.add_argument("--file", required=True); a.add_argument("--status", required=True, choices=sorted(ALLOWED_REVIEW))
    a.add_argument("--reviewer", required=True); a.add_argument("--review-date", default="")
    sub.add_parser("list", help="List registered sources and their ingestion eligibility.")
    args = p.parse_args()
    try:
        if args.command == "register":
            rec = register_source(args.file, title=args.title, publisher=args.publisher, jurisdiction=args.jurisdiction,
                specialty=args.specialty, edition=args.edition, publication_date=args.publication_date,
                licence_name=args.licence_name, licence_url=args.licence_url, commercial_use=args.commercial_use,
                ai_ingestion_permission=args.ai_ingestion_permission,
                permission_reference=args.permission_reference, attribution=args.attribution, reviewer=args.reviewer,
                review_status=args.review_status, review_date=args.review_date, effective_date=args.effective_date)
            print(json.dumps(rec, ensure_ascii=False, indent=2))
        elif args.command == "review":
            print(json.dumps(update_review(args.file, args.status, args.reviewer, args.review_date), ensure_ascii=False, indent=2))
        else:
            eligible = eligible_sources()
            for item in load_registry()["sources"]:
                print(f"{'ELIGIBLE' if item.get('file') in eligible else 'BLOCKED'} | {item.get('file')} | {item.get('title')} | rights={item.get('commercial_use')} | AI={item.get('ai_ingestion_permission', 'unknown')} | review={item.get('review_status')}")
    except RegistryError as exc:
        p.error(str(exc))

if __name__ == "__main__":
    main()
