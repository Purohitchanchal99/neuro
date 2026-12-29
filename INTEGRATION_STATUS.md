# Neuronox Combined Repository — Integration Status

## Components

- `core/`: Neuronox application, authentication, consented patient context, safety, clinician-governance response labels, local RAG and model adapters.
- `knowledge/`: country/profession/specialty-aware source catalogue, licence-gated downloader/ingestion, page-level citations and read-only search API.

## Core ↔ Knowledge integration

The source tree contains a conditional adapter: `core/knowledge_client.py`. In `core/app.py`, Core calls it when `NEURONOX_KNOWLEDGE_API_URL` is configured. If the variable is unset, the API returns no documents, or the adapter raises its handled API error, Core falls back to its local hash-verified RAG index.

This means the adapter code exists; it does **not** mean the live service connection has been verified. The current tests cover a mocked adapter response and missing-URL behavior. They do not prove a complete Core chat → live Knowledge API → user-visible page citation flow.

### Known integration risks to resolve before release

1. Knowledge API search returns BM25-derived scores, while Core's `MIN_SCORE = 0.78` threshold was defined for local embedding retrieval. These score scales are not calibrated or interchangeable. Do not treat a Knowledge API score as passing the local threshold until a representative retrieval evaluation establishes a separate threshold.
2. The current adapter maps `reviewer` to a generic literal rather than extracting an actual clinician identity from the API response. That must not be presented as evidence of an individual clinical review. Reviewer and review date must be sourced from the Knowledge API's verified review metadata, or omitted.
3. A live end-to-end test is required for API success, API outage/fallback, no approved sources, citation page retrieval, and user-visible citation rendering.
4. The Knowledge API has no authentication by design. Keep it bound to localhost/private network and do not expose it to the public internet.

## Knowledge status

The committed test/report documentation describes the initial catalogue as 12 candidate sources, all `UNASSESSED`, with zero licence-verified, downloaded, ingested or approved sources at that audit point. Re-check the current registry before making a new status claim. The API's retrieval query is designed to return only sources passing the approval and ingestion gates.

## Historical tests

`TEST_RESULTS.md` records 267 Core tests and 65 Knowledge tests (332 total) on 2026-12-13. These are historical recorded results, not fresh results for the current commit. Rerun both suites after changes and add the missing end-to-end test.

## Safety and release boundary

- This is a software prototype, not a medical device and not clinically validated.
- AI outputs are drafts; the repository does not yet provide a complete verified-clinician identity and response-review workflow.
- Emergency handling, source approval, licensing and clinical review require qualified human validation.
- Never use real patient data in this prototype.
- Do not claim public medical readiness, diagnostic accuracy or clinical validation until the appropriate evidence and review exist.

## Component setup

See `core/README.md` and `knowledge/README.md`. Dependencies and test commands are separate. The Knowledge API is read-only and intentionally unauthenticated because Core is expected to own authentication; enforce that boundary operationally.
