"""Conservative lexical grounding checks for retrieved medical evidence."""
from __future__ import annotations

import re
from typing import Any

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "for", "from",
    "had", "has", "have", "he", "in", "is", "it", "its", "may", "of", "on", "or",
    "that", "the", "their", "this", "to", "was", "were", "will", "with", "you", "your",
}


def content_terms(text: str) -> set[str]:
    words = re.findall(r"[\w]+", (text or "").lower(), flags=re.UNICODE)
    return {word for word in words if len(word) >= 3 and word not in _STOPWORDS}


def check_citation_grounding(reply: str, docs: list[dict[str, Any]],
                             minimum_coverage: float = 0.35) -> dict[str, Any]:
    """Report lexical support. This is a safety aid, not proof of medical correctness."""
    evidence = "\n".join(str(doc.get("text") or "") for doc in docs)
    evidence_terms = content_terms(evidence)
    sentences = [part.strip() for part in re.split(r"(?<=[.!?\n])\s*", reply or "") if part.strip()]

    checked = []
    supported = 0
    for sentence in sentences:
        terms = content_terms(sentence)
        if not terms:
            continue
        overlap = len(terms & evidence_terms) / len(terms)
        is_supported = overlap >= minimum_coverage
        if is_supported:
            supported += 1
        checked.append({"sentence": sentence[:300], "lexical_overlap": round(overlap, 3),
                        "supported_by_retrieved_text": is_supported})

    if not checked:
        status = "no_material_claims_checked"
    else:
        coverage = supported / len(checked)
        if coverage >= 0.8:
            status = "mostly_grounded"
        elif coverage >= 0.5:
            status = "partially_grounded"
        else:
            status = "weakly_grounded"

    return {
        "status": status,
        "claim_count": len(checked),
        "supported_claim_count": supported,
        "lexical_check_is_not_clinical_validation": True,
        "claims": checked,
    }
