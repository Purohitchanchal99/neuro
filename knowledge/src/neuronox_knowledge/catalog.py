"""Catalog (catalog/sources.json): load, normalise, validate, atomically update."""
import json
import os
import tempfile
from pathlib import Path

from . import policy
from .constants import PROFESSION_SLUGS, SHARED_PROFESSION
from .countries import all_plugins
from .errors import CatalogError
from .fields import CATALOG_FIELDS
from .jsonschema_lite import validate
from .schemas_gen import SCHEMA_VERSION, catalog_schema, source_schema


def load_envelope(path):
    path = Path(path)
    if not path.exists():
        raise CatalogError(f"catalog not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CatalogError(f"catalog is not valid JSON: {exc}") from exc


def normalize(entry):
    """Fill defaults, keep field order, add derived fields."""
    out = {}
    for key, default in CATALOG_FIELDS.items():
        value = entry.get(key, default)
        out[key] = list(value) if isinstance(value, list) else value
    for key in entry:
        if key not in out:
            out[key] = entry[key]  # unknown keys are reported by validation
    return out


def with_derived(entry):
    e = dict(entry)
    e["classification"] = policy.derive_classification(e)
    e["access_class"] = policy.derive_access_class(e)
    return e


def semantic_errors(entry, plugins=None):
    plugins = plugins if plugins is not None else all_plugins()
    errs = []
    sid = entry.get("source_id")
    plugin = plugins.get(entry.get("country"))
    if plugin is None:
        errs.append(f"unknown country {entry.get('country')!r} (no plugin; known: {sorted(plugins)})")
    else:
        errs += plugin.validate_source(entry)
    prof = entry.get("profession")
    applicable = entry.get("applicable_professions") or []
    if prof == SHARED_PROFESSION:
        if not applicable:
            errs.append("profession 'shared' requires non-empty applicable_professions")
    elif applicable:
        errs.append("applicable_professions only allowed when profession is 'shared' (professions are never mixed)")
    tier = entry.get("permission_status")
    if tier in ("A", "B") and entry.get("licence_verified") is not True:
        errs.append("tier A/B requires licence_verified=true with evidence")
    if tier in ("C", "D", "E", "UNASSESSED"):
        if entry.get("AI_ingestion_allowed") is True or entry.get("commercial_use_allowed") is True:
            errs.append(f"tier {tier} cannot assert commercial_use_allowed/AI_ingestion_allowed = true")
    if entry.get("licence_verified") is True:
        errs += [f"licence_verified=true but {m}" for m in policy.licence_evidence_failures(entry)]
    if entry.get("source_verified") is True and not entry.get("source_verified_by"):
        errs.append("source_verified=true requires source_verified_by")
    if entry.get("clinical_review_status") == "reviewed":
        errs += [f"clinical review: {m}" for m in policy.review_failures(entry)]
    if entry.get("approved_for_retrieval") is True:
        errs += [f"approved_for_retrieval=true but {m}" for m in policy.approval_gate(entry)]
    url = entry.get("download_url")
    loopback = url and url.startswith(("http://127.0.0.1", "http://localhost"))  # local test servers only
    if url and not url.startswith("https://") and not loopback:
        errs.append("download_url must be https")
    exp = entry.get("expected_checksum_sha256")
    if exp is not None and len(exp) != 64:
        errs.append("expected_checksum_sha256 must be 64 hex chars")
    fname = entry.get("filename")
    if fname and (set(fname) - set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-") or fname.startswith(".")):
        errs.append("filename may only contain letters, digits, '.', '_' and '-'")
    return [f"{sid}: {e}" for e in errs]


def validate_entries(entries, plugins=None):
    """Return list of error strings; empty list = valid."""
    errs, seen = [], set()
    schema = source_schema()
    for i, entry in enumerate(entries):
        for e in validate(entry, schema, path=f"sources[{i}]"):
            errs.append(e)
        sid = entry.get("source_id")
        if sid in seen:
            errs.append(f"duplicate source_id {sid!r}")
        seen.add(sid)
        if isinstance(sid, str):
            errs += semantic_errors(entry, plugins)
    return errs


def load_validated(path, plugins=None):
    env = load_envelope(path)
    envelope_errs = validate(env, {k: v for k, v in catalog_schema().items() if k != "$defs"} | {
        "properties": {**catalog_schema()["properties"], "sources": {"type": "array"}}})
    if envelope_errs:
        raise CatalogError("; ".join(envelope_errs))
    if env.get("schema_version") != SCHEMA_VERSION:
        raise CatalogError(f"unsupported schema_version {env.get('schema_version')!r}")
    entries = [normalize(e) for e in env["sources"]]
    errs = validate_entries(entries, plugins)
    if errs:
        raise CatalogError("catalog invalid:\n  " + "\n  ".join(errs))
    return env, entries


def save_envelope(path, env, entries):
    env = dict(env)
    env["sources"] = [normalize(e) for e in entries]
    payload = json.dumps(env, indent=2, ensure_ascii=False) + "\n"
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def update_source(path, source_id, changes, plugins=None):
    """Apply changes to one entry; validate the WHOLE catalog; write only if valid."""
    env = load_envelope(path)
    entries = [normalize(e) for e in env["sources"]]
    for e in entries:
        if e["source_id"] == source_id:
            e.update(changes)
            break
    else:
        raise CatalogError(f"unknown source_id {source_id!r}")
    errs = validate_entries(entries, plugins)
    if errs:
        raise CatalogError("refusing to save, catalog would be invalid:\n  " + "\n  ".join(errs))
    save_envelope(path, env, entries)
    return next(e for e in entries if e["source_id"] == source_id)
