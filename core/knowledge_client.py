"""Client adapter for the separately governed Neuronox Knowledge REST API."""
from __future__ import annotations

import json
import os
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class KnowledgeAPIError(RuntimeError):
    pass


def knowledge_api_url() -> str:
    return os.getenv("NEURONOX_KNOWLEDGE_API_URL", "").rstrip("/")


def search_knowledge(query: str, k: int = 4, country: str | None = None,
                     profession: str | None = None, specialty: str | None = None,
                     timeout: float = 5.0) -> tuple[list[dict], float]:
    """Search approved Knowledge API pages and return Core-RAG-compatible documents."""
    base = knowledge_api_url()
    if not base:
        return [], 0.0

    params = {"q": query, "limit": max(1, min(int(k), 50))}
    if country:
        params["country"] = country
    if profession:
        params["profession"] = profession
    if specialty:
        params["specialty"] = specialty

    try:
        req = Request(base + "/v1/search?" + urlencode(params), headers={"Accept": "application/json"})
        with urlopen(req, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        raise KnowledgeAPIError("Knowledge API unavailable or returned an invalid response") from exc

    docs = []
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list):
        raise KnowledgeAPIError("Knowledge API returned malformed search results")

    for rank, result in enumerate(results[:k]):
        if not isinstance(result, dict) or not isinstance(result.get("citation"), dict):
            continue
        citation = result["citation"]
        source_id = citation.get("source_id")
        page_no = citation.get("page_number")
        if not source_id or page_no is None:
            continue

        try:
            page_req = Request(
                base + "/v1/sources/" + str(source_id).replace(" ", "-") + "/pages/" + str(page_no),
                headers={"Accept": "application/json"},
            )
            with urlopen(page_req, timeout=timeout) as page_response:
                page_payload = json.loads(page_response.read().decode("utf-8"))
        except Exception as exc:
            raise KnowledgeAPIError("Knowledge API page retrieval failed") from exc

        text = page_payload.get("text") if isinstance(page_payload, dict) else None
        page_citation = page_payload.get("citation") if isinstance(page_payload, dict) else citation
        if not isinstance(text, str) or not text.strip():
            continue

        page_citation = page_citation if isinstance(page_citation, dict) else citation
        docs.append({
            "source": f"{source_id} (p{page_no})",
            "source_id": source_id,
            "source_title": page_citation.get("title"),
            "publisher": page_citation.get("publisher"),
            "jurisdiction": page_citation.get("country"),
            "specialty": page_citation.get("specialty"),
            "edition": page_citation.get("edition"),
            "publication_date": page_citation.get("publication_year"),
            "licence_name": page_citation.get("licence"),
            "licence_url": page_citation.get("licence_url"),
            "attribution": page_citation.get("attribution_text"),
            "reviewer": "reviewed source",
            "review_date": None,
            "effective_date": None,
            "source_version": page_citation.get("edition") or page_citation.get("publication_year"),
            "page": f"p{page_no}",
            "chunk_index": rank,
            "category": page_citation.get("classification") or page_citation.get("specialty") or "general",
            "text": text,
        })

    if not docs:
        return [], 0.0
    top_score = max(float(result.get("score", 0.0)) for result in results if isinstance(result, dict))
    return docs[:k], top_score
