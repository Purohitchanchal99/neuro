# Implementation report: Phase 1 (honest status)

Produced in a sandbox **with no internet access**. Everything below distinguishes *implemented*, *tested*, *downloaded* and *pending*.

## Implemented and tested (65 automated tests, all passing; run with `python -m unittest discover -s tests`)
| Area | What exists | How it was tested |
|---|---|---|
| Registry | 25 spec fields + evidence/review/approval fields; JSON catalogue + SQLite; derived `classification` and `access_class` | schema + semantic validation tests, sync idempotence/state preservation, orphan handling, audit log |
| Licence tiers A-E (+UNASSESSED) | Pure-function gates in `policy.py`; 11 separate blocker conditions for download | one test per missing requirement; free-to-read-only never eligible |
| Evidence | licence URL, verifier, date, notes, saved licence page + SHA-256 required before A/B is accepted | validation tests; CLI refuses incomplete evidence |
| Default non-retrievability | Search/list/get/page all require approval + ingestion + all four statuses; SQLite triggers reject illegal approval | tests: default, reviewed-but-unapproved, sibling leak, revocation, 404 indistinguishable from unknown |
| Separation of free-to-read vs reusable | `access_class`; pipeline stores only reusable; unverified sources are never contacted | test asserts the server receives zero requests for a blocked source |
| Country plugins | India, USA, Shared + auto-discovery + entry points | test registers a new country with no core change |
| Profession/classification | 10 professions + shared; ophthalmology, optometry, dietetics, general medicine are separate classifications | tests on axes and filters; `shared` requires explicit applicable list |
| Downloader | https-only, retries with exponential back-off, magic-byte check, SHA-256, pinned-checksum check, duplicate detection, atomic move, provenance sidecar, no silent overwrite | local HTTP server tests: 503 retry then success, 404 no retry, max attempts, HTML-instead-of-PDF, checksum mismatch/match, overwrite refusal, duplicate |
| Ingestion | PDF/txt/md; page numbers, page labels, chapters and sections from PDF bookmarks; incremental; explicit re-ingest; tamper detection | reportlab-generated PDFs with bookmarks |
| Search | SQLite FTS5 (porter), filters, pagination, bm25 score, snippets, page-level citations | search tests incl. injection-safe query handling |
| REST API | Pure WSGI, read-only, 6 endpoints + OpenAPI, schema-valid responses | WSGI-level tests; also smoke-tested against a real socket with `neuronox-kb serve` |
| CLI | init, validate, list, licence-verify, source-verify, review, approve, revoke, download, verify-checksums, ingest, search, serve, reports, schemas | full end-to-end workflow test against a synthetic fixture |
| One-command script | `scripts/download_and_verify.py` (+ `.sh`, `.ps1`) | executed against the shipped catalogue: correctly downloads nothing |
| Schemas | 6 JSON Schemas generated from the vocabularies; published in `schemas/`; drift test | test compares files to generator |
| Packaging | `pip install -e .` works; `neuronox-kb` entry point | verified in a venv (offline, `--no-deps`) |

## Catalogue and downloads
* **12 candidate sources** (USA 8, India 3, Shared 1), all `UNASSESSED`. Licence strings are *claims to verify*, not findings.
* **Downloaded resources: 0. Ingested documents: 0. Approved for retrieval: 0.** No sample "legally permitted downloaded resources" exist yet,
  because none has been licence-verified, and this sandbox cannot reach the internet. Test PDFs are synthetic fixtures inside the tests only.
* Profession coverage gaps (no candidate source yet): specialist_doctor (only via shared StatPearls), optometrist (only shared NEI),
  clinical_nutritionist (only shared), dentist (only shared microbiology), nurse (shared only), physiotherapist (shared only). See `docs/LICENCE_AUDIT_REPORT.md`.
* Several URLs/editions are recorded at site level and flagged "to be confirmed" in `catalog_notes`; exact file URLs are deliberately empty.

## Not tested / known limitations
* **Real internet downloads and `licence-verify --fetch` are untested** (no network). The default `UrllibFetcher` follows redirects without domain checks.
* **pytest itself was not run** (not installable offline); tests are stdlib `unittest` and should run under pytest. `reportlab` (dev dependency) is required for PDF fixtures.
* Scanned PDFs (no text layer) are rejected for ingestion; OCR is out of scope. Datasets are catalogued but cannot be approved for retrieval in Phase 1.
* Chapter/section detection depends on PDF bookmarks; PDFs without outlines get page-level citations only.
* Only PDF/txt/md ingestion. No semantic/vector search (keyword FTS5 only).
* Single-writer SQLite; API has no auth/rate-limit by design (Core owns that).
* Licence classification is an engineering control, not legal advice.

## Pending (Phase 2 candidates)
Human licence assessment of each candidate (start with OpenStax and USDA FoodData Central); exact file URLs; first verified downloads and sample set;
dataset ingestion (FoodData Central, IFCT if permitted); clinician review workflow; more candidates for under-covered professions; OCR; vector search; permission requests for tier D sources.
