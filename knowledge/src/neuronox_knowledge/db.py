import json
import sqlite3
from pathlib import Path

from .fields import ALL_COLUMNS, BOOL_FIELDS, INT_FIELDS, JSON_FIELDS

_APPROVAL_CONDITION = (
    "NEW.approved_for_retrieval = 1 AND NOT ("
    "NEW.source_verified = 1 AND NEW.licence_verified = 1 "
    "AND NEW.clinical_review_status = 'reviewed' "
    "AND NEW.permission_status IN ('A','B') "
    "AND NEW.commercial_use_allowed = 1 AND NEW.\"AI_ingestion_allowed\" = 1)"
)


def _col_def(name):
    if name in BOOL_FIELDS or name in INT_FIELDS:
        typ = "INTEGER"
    else:
        typ = "TEXT"
    if name == "source_id":
        return "source_id TEXT PRIMARY KEY"
    return f'"{name}" {typ}'


SCHEMA = f"""
CREATE TABLE IF NOT EXISTS sources ({", ".join(_col_def(c) for c in ALL_COLUMNS)});
CREATE INDEX IF NOT EXISTS idx_sources_checksum ON sources(checksum_sha256);
CREATE INDEX IF NOT EXISTS idx_sources_country_prof ON sources(country, profession);
CREATE TABLE IF NOT EXISTS pages (
    source_id TEXT NOT NULL REFERENCES sources(source_id) ON DELETE CASCADE,
    page_no INTEGER NOT NULL,
    page_label TEXT, chapter TEXT, section TEXT, text TEXT NOT NULL,
    PRIMARY KEY (source_id, page_no)
);
CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
    text, source_id UNINDEXED, page_no UNINDEXED, tokenize = 'porter unicode61');
CREATE TABLE IF NOT EXISTS download_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL DEFAULT (datetime('now')),
    source_id TEXT NOT NULL, attempt INTEGER, outcome TEXT NOT NULL, http_status INTEGER, message TEXT);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL DEFAULT (datetime('now')),
    source_id TEXT, event TEXT NOT NULL, detail TEXT);
CREATE TRIGGER IF NOT EXISTS trg_sources_approval_ins BEFORE INSERT ON sources
WHEN {_APPROVAL_CONDITION}
BEGIN SELECT RAISE(ABORT, 'approved_for_retrieval requires source+licence verification, clinical review and tier A/B with explicit commercial/AI permission'); END;
CREATE TRIGGER IF NOT EXISTS trg_sources_approval_upd BEFORE UPDATE ON sources
WHEN {_APPROVAL_CONDITION}
BEGIN SELECT RAISE(ABORT, 'approved_for_retrieval requires source+licence verification, clinical review and tier A/B with explicit commercial/AI permission'); END;
"""


def connect(path):
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def encode(name, value):
    if name in JSON_FIELDS:
        return json.dumps(value if value is not None else [])
    if name in BOOL_FIELDS:
        return None if value is None else int(bool(value))
    return value


def row_to_dict(row):
    if row is None:
        return None
    d = dict(row)
    for name in JSON_FIELDS:
        if name in d:
            d[name] = json.loads(d[name]) if d[name] else []
    for name in BOOL_FIELDS:
        if name in d and d[name] is not None:
            d[name] = bool(d[name])
    return d


def audit(conn, source_id, event, detail=""):
    conn.execute("INSERT INTO audit_log(source_id, event, detail) VALUES (?,?,?)", (source_id, event, detail))
