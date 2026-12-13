"""The licence / review gates. Pure functions over a source dict; the only place gate logic lives."""
import re
from datetime import date

from .constants import DOWNLOADABLE_TIERS, PROFESSIONS

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _valid_date(value):
    try:
        date.fromisoformat(str(value))
        return True
    except (TypeError, ValueError):
        return False


def derive_classification(src):
    prof = src.get("profession")
    if prof in PROFESSIONS:
        return PROFESSIONS[prof][1]
    return "shared" if prof == "shared" else None


def derive_access_class(src):
    tier = src.get("permission_status")
    if tier in DOWNLOADABLE_TIERS:
        return "reusable" if src.get("licence_verified") else "unassessed"
    return {
        "C": "free_to_read_only",
        "D": "permission_required",
        "E": "not_permitted",
    }.get(tier, "unassessed")


def licence_evidence_failures(src):
    """Evidence that must exist before licence_verified=true is believable."""
    fails = []
    url = src.get("licence_url") or ""
    if not url.startswith(("https://", "http://")):
        fails.append("licence_url missing")
    if not src.get("licence_verified_by"):
        fails.append("licence_verified_by missing")
    if not _valid_date(src.get("verification_date")):
        fails.append("verification_date missing/invalid")
    if len((src.get("licence_notes") or "").strip()) < 20:
        fails.append("licence_notes (verification notes, >=20 chars) missing")
    if not _SHA256.match(src.get("licence_snapshot_sha256") or ""):
        fails.append("licence_snapshot_sha256 (stored copy of licence page) missing")
    if not src.get("licence"):
        fails.append("licence name missing")
    return fails


def licence_gate(src):
    """Failures preventing the source from being used commercially for AI ingestion."""
    fails = []
    if src.get("permission_status") not in DOWNLOADABLE_TIERS:
        fails.append(f"permission tier is {src.get('permission_status')!r}; only A/B may be stored")
    if src.get("licence_verified") is not True:
        fails.append("licence not verified")
    else:
        fails += licence_evidence_failures(src)
    if src.get("commercial_use_allowed") is not True:
        fails.append("commercial_use_allowed is not explicitly true")
    if src.get("AI_ingestion_allowed") is not True:
        fails.append("AI_ingestion_allowed is not explicitly true")
    return fails


def download_gate(src):
    fails = licence_gate(src)
    if src.get("source_verified") is not True:
        fails.append("source not verified")
    url = src.get("download_url") or ""
    if not url:
        fails.append("download_url missing")
    return fails


def review_failures(src):
    fails = []
    if src.get("clinical_review_status") != "reviewed":
        fails.append("clinical review not completed")
    else:
        if not src.get("clinical_reviewer"):
            fails.append("clinical_reviewer missing")
        if not _valid_date(src.get("clinical_review_date")):
            fails.append("clinical_review_date missing/invalid")
    return fails


def approval_gate(src):
    """Static gates for approved_for_retrieval (ingestion state is checked separately)."""
    fails = licence_gate(src)
    if src.get("source_verified") is not True:
        fails.append("source not verified")
    fails += review_failures(src)
    if src.get("resource_type") == "dataset":
        fails.append("dataset retrieval is out of scope in Phase 1")
    return fails


def download_eligible(src):
    return not download_gate(src)
