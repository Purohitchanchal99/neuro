"""Public Python interface for Neuronox Core: read-only search over APPROVED knowledge only."""
import re
from pathlib import Path

from . import db as dbm
from .config import Settings
from .constants import GUIDANCE_NOTICE, PROFESSIONS
from .countries import all_plugins
from .errors import NotFound

# The single definition of "retrievable". Mirrors the DB trigger and policy.approval_gate.
APPROVED_SQL = (
    "s.approved_for_retrieval = 1 AND s.ingestion_status = 'ingested' AND s.licence_verified = 1 "
    "AND s.source_verified = 1 AND s.clinical_review_status = 'reviewed' "
    "AND s.permission_status IN ('A','B') AND s.commercial_use_allowed = 1 AND s.\"AI_ingestion_allowed\" = 1"
)
FILTERS = ("country", "profession", "classification", "specialty", "subject", "language", "resource_type")


def _review_status(s):
    return {
        "source_verified": bool(s["source_verified"]),
        "licence_verified": bool(s["licence_verified"]),
        "clinical_review_status": s["clinical_review_status"],
        "approved_for_retrieval": bool(s["approved_for_retrieval"]),
    }


def _public_source(s):
    return {
        "source_id": s["source_id"], "title": s["title"], "author": s["author"], "publisher": s["publisher"],
        "edition": s["edition"], "publication_year": s["publication_year"], "source_url": s["source_url"],
        "country": s["country"], "profession": s["profession"],
        "applicable_professions": s["applicable_professions"], "classification": s["classification"],
        "specialty": s["specialty"], "subject": s["subject"], "resource_type": s["resource_type"],
        "language": s["language"], "licence": s["licence"], "licence_url": s["licence_url"],
        "access_class": s["access_class"], "attribution_required": bool(s["attribution_required"])
        if s["attribution_required"] is not None else None,
        "attribution_text": s["attribution_text"],
        "redistribution_allowed": s["redistribution_allowed"], "page_count": s["page_count"],
        "checksum_sha256": s["checksum_sha256"], "verification_date": s["verification_date"],
        "review_status": _review_status(s),
    }


def _citation(s, page):
    return {
        "source_id": s["source_id"], "title": s["title"], "author": s["author"], "publisher": s["publisher"],
        "edition": s["edition"], "publication_year": s["publication_year"], "source_url": s["source_url"],
        "country": s["country"], "profession": s["profession"], "classification": s["classification"],
        "specialty": s["specialty"], "subject": s["subject"], "licence": s["licence"],
        "licence_url": s["licence_url"], "attribution_required": s["attribution_required"],
        "attribution_text": s["attribution_text"], "page_number": page["page_no"],
        "page_label": page["page_label"], "chapter": page["chapter"], "section": page["section"],
        "checksum_sha256": s["checksum_sha256"], "review_status": _review_status(s),
    }


class KnowledgeLibrary:
    def __init__(self, conn, settings=None):
        self.conn, self.settings = conn, settings

    @classmethod
    def open(cls, home=None):
        settings = Settings.from_env(home)
        return cls(dbm.connect(settings.db_path), settings)

    def close(self):
        self.conn.close()

    # -- internal -------------------------------------------------------------------------
    def _where(self, filters):
        clauses, params = [], []
        for key, val in filters.items():
            if val is None:
                continue
            if key not in FILTERS:
                raise ValueError(f"unknown filter {key!r}")
            if key == "profession":
                clauses.append("(s.profession = ? OR (s.profession = 'shared' AND s.applicable_professions LIKE ?))")
                params += [val, f'%"{val}"%']
            else:
                clauses.append(f"s.{key} = ?")
                params.append(val)
        return clauses, params

    # -- public API -----------------------------------------------------------------------
    def search(self, query, limit=10, offset=0, **filters):
        terms = re.findall(r"\w+", query or "", re.UNICODE)[:20]
        if not terms:
            raise ValueError("query must contain at least one word")
        limit = max(1, min(int(limit), 50))
        offset = max(0, int(offset))
        match = " ".join(f'"{t}"' for t in terms)
        clauses, params = self._where(filters)
        where = " AND ".join([APPROVED_SQL] + clauses)
        base = f"FROM pages_fts f JOIN sources s ON s.source_id = f.source_id WHERE pages_fts MATCH ? AND {where}"
        total = self.conn.execute(f"SELECT COUNT(*) {base}", [match] + params).fetchone()[0]
        rows = self.conn.execute(
            f"SELECT f.source_id, f.page_no, bm25(pages_fts) AS score, snippet(pages_fts, 0, '[', ']', ' ... ', 24) AS snip "
            f"{base} ORDER BY score LIMIT ? OFFSET ?", [match] + params + [limit, offset]).fetchall()
        hits = []
        for r in rows:
            s = dbm.row_to_dict(self.conn.execute("SELECT * FROM sources WHERE source_id=?", (r["source_id"],)).fetchone())
            page = self.conn.execute("SELECT * FROM pages WHERE source_id=? AND page_no=?",
                                     (r["source_id"], r["page_no"])).fetchone()
            hits.append({"score": float(-r["score"]), "snippet": r["snip"], "citation": _citation(s, dict(page))})
        return {"query": query, "total_matches": total, "limit": limit, "offset": offset,
                "results": hits, "notice": GUIDANCE_NOTICE}

    def list_sources(self, limit=100, offset=0, **filters):
        clauses, params = self._where(filters)
        where = " AND ".join([APPROVED_SQL] + clauses)
        rows = self.conn.execute(
            f"SELECT * FROM sources s WHERE {where} ORDER BY s.country, s.profession, s.source_id LIMIT ? OFFSET ?",
            params + [max(1, min(int(limit), 200)), max(0, int(offset))]).fetchall()
        return [_public_source(dbm.row_to_dict(r)) for r in rows]

    def get_source(self, source_id):
        row = self.conn.execute(f"SELECT * FROM sources s WHERE s.source_id = ? AND {APPROVED_SQL}", (source_id,)).fetchone()
        if row is None:
            # Deliberately identical for 'unknown' and 'not approved': unapproved material is invisible.
            raise NotFound(f"no approved source {source_id!r}")
        return _public_source(dbm.row_to_dict(row))

    def get_page(self, source_id, page_no):
        row = self.conn.execute(f"SELECT * FROM sources s WHERE s.source_id = ? AND {APPROVED_SQL}", (source_id,)).fetchone()
        if row is None:
            raise NotFound(f"no approved source {source_id!r}")
        page = self.conn.execute("SELECT * FROM pages WHERE source_id=? AND page_no=?", (source_id, int(page_no))).fetchone()
        if page is None:
            raise NotFound(f"page {page_no} not found in {source_id!r}")
        return {"text": page["text"], "citation": _citation(dbm.row_to_dict(row), dict(page)), "notice": GUIDANCE_NOTICE}

    def taxonomy(self):
        return {
            "countries": [{"key": k, "name": p.name, "iso_code": p.iso_code} for k, p in sorted(all_plugins().items())],
            "professions": [{"slug": k, "label": v[0], "classification": v[1]} for k, v in PROFESSIONS.items()],
        }

    def stats(self):
        """Aggregate counts only; never exposes unapproved content."""
        q = lambda sql: self.conn.execute(sql).fetchone()[0]  # noqa: E731
        return {
            "sources_catalogued": q("SELECT COUNT(*) FROM sources"),
            "sources_retrievable": q(f"SELECT COUNT(*) FROM sources s WHERE {APPROVED_SQL}"),
            "pages_retrievable": q(f"SELECT COUNT(*) FROM pages p JOIN sources s ON s.source_id=p.source_id WHERE {APPROVED_SQL}"),
        }
