"""Field definitions for the source registry (JSON catalog + SQLite)."""

# Curated, human-asserted fields. Stored in catalog/sources.json (git-audited).
CATALOG_FIELDS = {
    "source_id": None,
    "country": None,
    "profession": None,
    "applicable_professions": [],
    "specialty": None,
    "subject": None,
    "title": None,
    "author": None,
    "publisher": None,
    "edition": None,
    "publication_year": None,
    "source_url": None,
    "download_url": None,
    "filename": None,
    "resource_type": None,
    "language": "en",
    "licence": None,
    "licence_url": None,
    "free_to_read": None,
    "commercial_use_allowed": None,
    "AI_ingestion_allowed": None,
    "redistribution_allowed": None,
    "attribution_required": None,
    "attribution_text": None,
    "permission_status": "UNASSESSED",
    "licence_verified": False,
    "licence_verified_by": None,
    "verification_date": None,
    "licence_notes": None,
    "licence_snapshot_path": None,
    "licence_snapshot_sha256": None,
    "source_verified": False,
    "source_verified_by": None,
    "clinical_review_status": "not_reviewed",
    "clinical_reviewer": None,
    "clinical_review_date": None,
    "approved_for_retrieval": False,
    "expected_checksum_sha256": None,
    "catalog_notes": None,
}

# Operational state. Stored in SQLite only; never edited by hand.
STATE_FIELDS = {
    "download_status": "not_downloaded",
    "checksum_sha256": None,
    "file_path": None,
    "page_count": None,
    "ingestion_status": "not_ingested",
    "ingested_checksum": None,
    "duplicate_of": None,
    "last_error": None,
    "downloaded_at": None,
}

DERIVED_FIELDS = ("classification", "access_class")

# Tri-state / boolean columns (None = unknown).
BOOL_FIELDS = (
    "free_to_read", "commercial_use_allowed", "AI_ingestion_allowed",
    "redistribution_allowed", "attribution_required", "licence_verified",
    "source_verified", "approved_for_retrieval",
)
INT_FIELDS = ("publication_year", "page_count")
JSON_FIELDS = ("applicable_professions",)

ALL_COLUMNS = tuple(CATALOG_FIELDS) + tuple(STATE_FIELDS) + DERIVED_FIELDS
