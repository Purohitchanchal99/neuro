# Integrating with Neuronox Core
This repo is independent. Core should treat it as a read-only dependency and keep its own auth, patient memory and decision logic.

**Python (in-process):**
```python
from neuronox_knowledge import KnowledgeLibrary
lib = KnowledgeLibrary.open(home="/srv/neuronox-knowledge")
res = lib.search("beta blockers hypertension", profession="general_physician", limit=5)
for hit in res["results"]:
    c = hit["citation"]      # c["source_id"], c["page_number"], c["chapter"], c["licence"], c["attribution_text"], ...
```
**REST:** `GET /v1/search?q=...` (see `API_CONTRACT.md`); validate with `schemas/search_response.schema.json`.

**Obligations for Core**
1. Show or retain the citation (source, page, licence/attribution) with any text derived from a hit.
2. Never present retrieved text as doctor-approved *advice*: the `review_status` flags describe the **source**, and the
   `notice` field must travel with the content.
3. An empty result means "nothing approved", not "no medical information exists".
4. Treat API 404 as final; do not try to reach files in `knowledge/` directly.
5. Pin to `/v1`; breaking changes will ship under `/v2` with new schemas.
