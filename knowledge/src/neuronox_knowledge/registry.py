"""SQLite registry: sync from catalog, state updates, snapshot export."""
import json
from pathlib import Path

from . import catalog as cat
from . import db as dbm
from .fields import ALL_COLUMNS, CATALOG_FIELDS, STATE_FIELDS
from .errors import NotFound

_WATCHED = ("permission_status", "licence_verified", "source_verified", "clinical_review_status",
            "approved_for_retrieval")


def get_source(conn, source_id):
    row = conn.execute("SELECT * FROM sources WHERE source_id = ?", (source_id,)).fetchone()
    if row is None:
        raise NotFound(f"source {source_id!r} not in registry (run `sync`?)")
    return dbm.row_to_dict(row)


def list_sources(conn):
    return [dbm.row_to_dict(r) for r in conn.execute("SELECT * FROM sources ORDER BY country, profession, source_id")]


def sync_catalog(conn, entries):
    """Upsert catalog entries; operational state is preserved. Returns summary dict."""
    summary = {"inserted": 0, "updated": 0, "unchanged": 0, "orphaned": []}
    ids = set()
    for entry in entries:
        e = cat.with_derived(entry)
        ids.add(e["source_id"])
        existing = conn.execute("SELECT * FROM sources WHERE source_id=?", (e["source_id"],)).fetchone()
        if existing is None:
            values = {**e, **STATE_FIELDS}
            cols = list(ALL_COLUMNS)
            conn.execute(
                f'INSERT INTO sources ({",".join(chr(34)+c+chr(34) for c in cols)}) VALUES ({",".join("?"*len(cols))})',
                [dbm.encode(c, values.get(c)) for c in cols])
            dbm.audit(conn, e["source_id"], "catalog_insert", f"tier={e['permission_status']}")
            summary["inserted"] += 1
            continue
        old = dbm.row_to_dict(existing)
        new_cols = [c for c in list(CATALOG_FIELDS) + ["classification", "access_class"]]
        changed = [c for c in new_cols if old.get(c) != e.get(c)]
        if not changed:
            summary["unchanged"] += 1
            continue
        sets = ", ".join(f'"{c}"=?' for c in changed)
        conn.execute(f"UPDATE sources SET {sets} WHERE source_id=?",
                     [dbm.encode(c, e[c]) for c in changed] + [e["source_id"]])
        watched = {c: (old.get(c), e.get(c)) for c in changed if c in _WATCHED}
        dbm.audit(conn, e["source_id"], "catalog_update", json.dumps({"changed": changed, "watched": watched}, default=str))
        summary["updated"] += 1
    for row in conn.execute("SELECT source_id FROM sources").fetchall():
        sid = row["source_id"]
        if sid not in ids:
            conn.execute("UPDATE sources SET approved_for_retrieval=0 WHERE source_id=?", (sid,))
            summary["orphaned"].append(sid)
            dbm.audit(conn, sid, "orphaned", "removed from catalog; retrieval approval revoked")
    conn.commit()
    return summary


def set_state(conn, source_id, **fields):
    bad = [k for k in fields if k not in STATE_FIELDS]
    if bad:
        raise ValueError(f"not state fields: {bad}")
    sets = ", ".join(f'"{k}"=?' for k in fields)
    conn.execute(f"UPDATE sources SET {sets} WHERE source_id=?", list(fields.values()) + [source_id])
    conn.commit()


def export_snapshot(conn, path):
    rows = list_sources(conn)
    payload = {"schema_version": "1.0", "description": "Generated snapshot of the SQLite registry (catalog + state). Do not edit.",
               "sources": rows}
    Path(path).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(rows)
