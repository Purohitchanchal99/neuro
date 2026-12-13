# Architecture

```
catalog/sources.json  --validate/sync-->  SQLite (sources, pages, pages_fts, download_log, audit_log)
        ^  (human-asserted facts)               ^  (operational state)
        |                                       |
  neuronox-kb licence-verify / source-verify / review / approve      Downloader -> Ingestion -> KnowledgeLibrary -> WSGI API
```

* **Catalog = curated truth.** All human-asserted facts (identity, licence, evidence, verification, clinical review,
  approval) live in `catalog/sources.json` so every change is a reviewable git diff. CLI commands edit it atomically and
  refuse to save if the *whole* catalogue would become invalid.
* **SQLite = operational state + index.** Download status, checksum, file path, page count, ingestion state, pages and an
  FTS5 index. Catalog sync upserts curated fields and **preserves** state. Removed catalogue entries are reported as orphans
  and their retrieval approval is revoked.
* **Gates live in one place:** `policy.py`. `library.APPROVED_SQL` and two SQLite triggers mirror the approval gate.
* **Classification is its own axis.** `profession` (10 + `shared`) maps to `classification`
  (general_medicine, specialist_medicine, ophthalmology, optometry, dietetics, clinical_nutrition, dentistry, nursing,
  physiotherapy, pharmacy). A source has one profession; foundational texts use `profession=shared` with an explicit
  `applicable_professions` list, so curricula are never silently mixed.
* **Country plugins** (`countries/`) provide folder layout, accreditation pointers and optional validation. Core code
  never names a country.
* **Dependencies:** `pypdf` only. The API is plain WSGI (stdlib), mountable in any WSGI server.

## Document lifecycle
`catalogued (UNASSESSED)` → licence verified (tier A/B + evidence) → source verified → **download** (policy gate, retries,
SHA-256, duplicate check, provenance sidecar) → **ingest** (page/chapter/section) → clinical review → approve → **retrievable**.
Any downgrade (e.g. review set back to `in_review`) revokes approval.
