# REST API contract (v1, read-only)
Base: `http://<host>:8780/v1`. JSON only. **No authentication by design** (Neuronox Core owns auth) – bind to localhost or a
private network. Machine-readable: `GET /v1/openapi.json`, and `schemas/*.json`.

| Method + path | Purpose |
|---|---|
| `GET /health` | status, version, aggregate counts (`sources_catalogued`, `sources_retrievable`, `pages_retrievable`) |
| `GET /search?q=&country=&profession=&classification=&specialty=&subject=&language=&resource_type=&limit=&offset=` | page-level search; `q` required; `limit` 1-50 |
| `GET /sources` | approved sources (same filters, `limit`, `offset`) |
| `GET /sources/{source_id}` | one approved source (`schemas/source_public.schema.json`) |
| `GET /sources/{source_id}/pages/{page_no}` | page text + citation (`schemas/page.schema.json`) |
| `GET /taxonomy` | countries, professions, classifications |

Search response: `schemas/search_response.schema.json`. Every hit has `score`, `snippet` and a `citation`
(source_id, title, author, publisher, edition, year, source_url, country, profession, classification, licence, licence_url,
attribution_required/text, **page_number, page_label, chapter, section**, checksum_sha256, and the four review flags).
Every response carries `notice`: reference material, not a diagnosis; clinical decisions stay with a licensed clinician.

Errors: `{"error": {"code": "...", "message": "..."}}` with 400 (bad request), 404 (unknown **or not approved** – deliberately
indistinguishable), 405 (non-GET), 500. `profession` filters also match `shared` sources whose `applicable_professions` include it.
