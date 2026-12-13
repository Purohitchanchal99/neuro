"""Generates the published JSON Schemas from the controlled vocabularies (no drift possible)."""
import json
from pathlib import Path

from .constants import (ACCESS_CLASSES, CLASSIFICATIONS, CLINICAL_REVIEW_STATUSES, PERMISSION_TIERS,
                        PROFESSION_SLUGS, RESOURCE_TYPES)
from .fields import BOOL_FIELDS, CATALOG_FIELDS, INT_FIELDS

SCHEMA_VERSION = "1.0"
DRAFT = "https://json-schema.org/draft/2020-12/schema"
_STR = {"type": ["string", "null"]}
_DATE = {"type": ["string", "null"], "pattern": r"^\d{4}-\d{2}-\d{2}$"}
_SHA = {"type": ["string", "null"], "pattern": r"^[0-9a-f]{64}$"}


def source_schema():
    props = {}
    for name in CATALOG_FIELDS:
        if name in BOOL_FIELDS:
            props[name] = {"type": ["boolean", "null"]}
        elif name in INT_FIELDS:
            props[name] = {"type": ["integer", "null"]}
        else:
            props[name] = dict(_STR)
    props["source_id"] = {"type": "string", "pattern": r"^[a-z0-9][a-z0-9_-]{2,79}$"}
    props["country"] = {"type": "string", "minLength": 1}
    props["profession"] = {"type": "string", "enum": list(PROFESSION_SLUGS)}
    props["applicable_professions"] = {"type": "array", "items": {"type": "string", "enum": list(PROFESSION_SLUGS[:-1])}}
    props["title"] = {"type": "string", "minLength": 1}
    props["resource_type"] = {"type": "string", "enum": list(RESOURCE_TYPES)}
    props["permission_status"] = {"type": "string", "enum": list(PERMISSION_TIERS)}
    props["clinical_review_status"] = {"type": "string", "enum": list(CLINICAL_REVIEW_STATUSES)}
    props["licence_verified"] = {"type": "boolean"}
    props["source_verified"] = {"type": "boolean"}
    props["approved_for_retrieval"] = {"type": "boolean"}
    for d in ("verification_date", "clinical_review_date"):
        props[d] = dict(_DATE)
    for h in ("licence_snapshot_sha256", "expected_checksum_sha256"):
        props[h] = dict(_SHA)
    return {
        "$schema": DRAFT,
        "$id": "neuronox-knowledge/source.schema.json",
        "title": "Neuronox knowledge source (catalog entry)",
        "type": "object",
        "required": ["source_id", "country", "profession", "title", "resource_type", "permission_status"],
        "properties": props,
        "additionalProperties": False,
    }


def catalog_schema():
    src = source_schema()
    src.pop("$schema")
    src.pop("$id")
    return {
        "$schema": DRAFT,
        "$id": "neuronox-knowledge/catalog.schema.json",
        "title": "Neuronox knowledge catalog",
        "type": "object",
        "required": ["schema_version", "sources"],
        "properties": {
            "schema_version": {"type": "string", "enum": [SCHEMA_VERSION]},
            "description": {"type": "string"},
            "sources": {"type": "array", "items": {"$ref": "#/$defs/source"}},
        },
        "additionalProperties": False,
        "$defs": {"source": src},
    }


_REVIEW = {
    "type": "object",
    "required": ["source_verified", "licence_verified", "clinical_review_status", "approved_for_retrieval"],
    "properties": {
        "source_verified": {"type": "boolean"},
        "licence_verified": {"type": "boolean"},
        "clinical_review_status": {"type": "string", "enum": list(CLINICAL_REVIEW_STATUSES)},
        "approved_for_retrieval": {"type": "boolean"},
    },
}

_CITATION = {
    "type": "object",
    "required": ["source_id", "title", "country", "profession", "classification", "licence",
                 "page_number", "checksum_sha256", "review_status"],
    "properties": {
        "source_id": {"type": "string"},
        "title": {"type": "string"},
        "author": _STR,
        "publisher": _STR,
        "edition": _STR,
        "publication_year": {"type": ["integer", "null"]},
        "source_url": _STR,
        "country": {"type": "string"},
        "profession": {"type": "string"},
        "classification": {"type": "string"},
        "specialty": _STR,
        "subject": _STR,
        "licence": _STR,
        "licence_url": _STR,
        "attribution_required": {"type": ["boolean", "null"]},
        "attribution_text": _STR,
        "page_number": {"type": "integer", "minimum": 1},
        "page_label": _STR,
        "chapter": _STR,
        "section": _STR,
        "checksum_sha256": _STR,
        "review_status": _REVIEW,
    },
}

_SOURCE_PUBLIC = {
    "type": "object",
    "required": ["source_id", "title", "country", "profession", "classification", "resource_type",
                 "language", "licence", "access_class", "review_status"],
    "properties": {
        "source_id": {"type": "string"},
        "title": {"type": "string"},
        "author": _STR,
        "publisher": _STR,
        "edition": _STR,
        "publication_year": {"type": ["integer", "null"]},
        "source_url": _STR,
        "country": {"type": "string"},
        "profession": {"type": "string"},
        "applicable_professions": {"type": "array", "items": {"type": "string"}},
        "classification": {"type": "string"},
        "specialty": _STR,
        "subject": _STR,
        "resource_type": {"type": "string", "enum": list(RESOURCE_TYPES)},
        "language": _STR,
        "licence": _STR,
        "licence_url": _STR,
        "access_class": {"type": "string", "enum": list(ACCESS_CLASSES)},
        "attribution_required": {"type": ["boolean", "null"]},
        "attribution_text": _STR,
        "redistribution_allowed": {"type": ["boolean", "null"]},
        "page_count": {"type": ["integer", "null"]},
        "checksum_sha256": _STR,
        "verification_date": _STR,
        "review_status": _REVIEW,
    },
}


def search_response_schema():
    return {
        "$schema": DRAFT,
        "$id": "neuronox-knowledge/search_response.schema.json",
        "title": "Search response (approved knowledge only)",
        "type": "object",
        "required": ["query", "total_matches", "limit", "offset", "results", "notice"],
        "properties": {
            "query": {"type": "string"},
            "total_matches": {"type": "integer", "minimum": 0},
            "limit": {"type": "integer", "minimum": 1},
            "offset": {"type": "integer", "minimum": 0},
            "notice": {"type": "string"},
            "results": {"type": "array", "items": {"$ref": "#/$defs/hit"}},
        },
        "additionalProperties": False,
        "$defs": {
            "citation": _CITATION,
            "hit": {
                "type": "object",
                "required": ["score", "snippet", "citation"],
                "properties": {
                    "score": {"type": "number"},
                    "snippet": {"type": "string"},
                    "citation": {"$ref": "#/$defs/citation"},
                },
                "additionalProperties": False,
            },
        },
    }


def source_public_schema():
    return {"$schema": DRAFT, "$id": "neuronox-knowledge/source_public.schema.json",
            "title": "Source as exposed by the API (approved sources only)", **_SOURCE_PUBLIC}


def page_schema():
    return {
        "$schema": DRAFT,
        "$id": "neuronox-knowledge/page.schema.json",
        "title": "Page text with citation",
        "type": "object",
        "required": ["text", "citation", "notice"],
        "properties": {"text": {"type": "string"}, "notice": {"type": "string"},
                       "citation": {"$ref": "#/$defs/citation"}},
        "additionalProperties": False,
        "$defs": {"citation": _CITATION},
    }


def error_schema():
    return {
        "$schema": DRAFT,
        "$id": "neuronox-knowledge/error.schema.json",
        "title": "Error response",
        "type": "object",
        "required": ["error"],
        "properties": {"error": {"type": "object", "required": ["code", "message"],
                                 "properties": {"code": {"type": "string"}, "message": {"type": "string"}}}},
    }


ALL_SCHEMAS = {
    "source.schema.json": source_schema,
    "catalog.schema.json": catalog_schema,
    "search_response.schema.json": search_response_schema,
    "source_public.schema.json": source_public_schema,
    "page.schema.json": page_schema,
    "error.schema.json": error_schema,
}


def export_schemas(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, fn in ALL_SCHEMAS.items():
        path = directory / name
        path.write_text(json.dumps(fn(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(path)
    return written
