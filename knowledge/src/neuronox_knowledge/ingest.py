"""Incremental ingestion of downloaded, licence-gated documents into the page/FTS index."""
from dataclasses import dataclass

from . import db as dbm
from . import policy, registry
from .errors import IngestionError, PolicyViolation
from .extract import extract_document
from .hashing import sha256_file


@dataclass
class IngestOutcome:
    source_id: str
    status: str
    message: str = ""


def ingest_source(settings, conn, source_id, reingest=False):
    src = registry.get_source(conn, source_id)
    blockers = policy.download_gate(src)
    if blockers:
        raise PolicyViolation(f"{source_id} not ingestable: " + "; ".join(blockers))
    if src["download_status"] != "downloaded" or not src["file_path"]:
        raise IngestionError(f"{source_id} has not been downloaded")
    path = settings.home / src["file_path"]
    if not path.exists():
        raise IngestionError(f"file missing: {path}")
    digest = sha256_file(path)
    if digest != src["checksum_sha256"]:
        raise IngestionError(f"file on disk does not match registered checksum for {source_id}")
    if src["ingestion_status"] == "ingested":
        if src["ingested_checksum"] == digest and not reingest:
            return IngestOutcome(source_id, "skipped", "already ingested, unchanged")
        if not reingest:
            raise IngestionError("already ingested from different content; pass reingest=True to replace explicitly")
    try:
        pages = extract_document(path)
        if not any(p.text for p in pages):
            raise IngestionError("no extractable text (scanned document?); OCR is out of scope in Phase 1")
    except IngestionError as exc:
        registry.set_state(conn, source_id, ingestion_status="failed", last_error=str(exc))
        raise
    with conn:
        conn.execute("DELETE FROM pages WHERE source_id=?", (source_id,))
        conn.execute("DELETE FROM pages_fts WHERE source_id=?", (source_id,))
        for p in pages:
            conn.execute("INSERT INTO pages(source_id,page_no,page_label,chapter,section,text) VALUES (?,?,?,?,?,?)",
                         (source_id, p.page_no, p.page_label, p.chapter, p.section, p.text))
            conn.execute("INSERT INTO pages_fts(text,source_id,page_no) VALUES (?,?,?)", (p.text, source_id, p.page_no))
        conn.execute("UPDATE sources SET ingestion_status='ingested', ingested_checksum=?, page_count=?, last_error=NULL "
                     "WHERE source_id=?", (digest, len(pages), source_id))
        dbm.audit(conn, source_id, "ingested", f"{len(pages)} pages")
    return IngestOutcome(source_id, "ingested", f"{len(pages)} pages")


def ingest_all(settings, conn, reingest=False):
    outcomes = []
    for src in registry.list_sources(conn):
        if src["download_status"] != "downloaded":
            continue
        try:
            outcomes.append(ingest_source(settings, conn, src["source_id"], reingest))
        except (IngestionError, PolicyViolation) as exc:
            outcomes.append(IngestOutcome(src["source_id"], "failed", str(exc)))
    return outcomes
