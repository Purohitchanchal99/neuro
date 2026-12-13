"""Clinical governance metadata for AI-generated medical drafts.

This module deliberately does not claim that a similarity score proves clinical
correctness. Every non-emergency model response remains a draft until a qualified
clinician reviews it in a future clinician workflow.
"""
from __future__ import annotations
from typing import Any

DRAFT_NOTICE = (
    "[AI DRAFT — NOT REVIEWED OR APPROVED BY A DOCTOR. Do not use this response "
    "as a diagnosis, prescription, or substitute for professional care.]"
)


def evidence_citations(docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return deduplicated, page-aware provenance; omit missing fields rather than inventing them."""
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for doc in docs:
        source_id = str(doc.get("source_id") or doc.get("source") or "")
        page = str(doc.get("page") or "")
        key = (source_id, page)
        if not source_id or key in seen:
            continue
        seen.add(key)
        item = {
            "source_id": source_id,
            "title": doc.get("source_title"),
            "citation": doc.get("source"),
            "page": page or None,
            "jurisdiction": doc.get("jurisdiction"),
            "specialty": doc.get("specialty"),
            "reviewer": doc.get("reviewer"),
            "review_date": doc.get("review_date"),
            "source_version": doc.get("source_version"),
        }
        out.append({k: v for k, v in item.items() if v not in (None, "")})
    return out


def build_clinical_review(docs: list[dict[str, Any]], score: float, min_score: float) -> dict[str, Any]:
    """Describe evidence sufficiency without presenting retrieval similarity as truth."""
    has_evidence = bool(docs)
    enough_similarity = has_evidence and score >= min_score
    citations = evidence_citations(docs)
    provenance_complete = bool(citations) and all(
        c.get("title") and c.get("page") and c.get("jurisdiction")
        and c.get("specialty") and c.get("reviewer") and c.get("review_date")
        for c in citations
    )
    if not has_evidence:
        evidence_status = "no_approved_evidence"
    elif not enough_similarity:
        evidence_status = "weak_retrieval_match"
    elif not provenance_complete:
        evidence_status = "incomplete_provenance"
    else:
        evidence_status = "retrieved_evidence_with_provenance"
    return {
        "status": "draft_requires_clinician_review",
        "doctor_approval_required": True,
        "evidence_status": evidence_status,
        "retrieval_score_is_not_clinical_confidence": True,
        "citation_count": len(citations),
        "patient_ready": False,
    }
