# Neuronox Repository Audit — 2026-12-29

## Scope
Read-only inspection of `phase11-release` in `Purohitchanchal99/neuro`, the repository tree, README, integration status, handoff, Core adapter/application files, and the locally available Phase 10 and Phase 11 ZIP archives. No application code was changed and no tests were run during this audit.

## Findings
- The repository contains the application under `core/` and the separately governed knowledge service under `knowledge/`.
- Core contains `knowledge_client.py`; `core/app.py` calls the Knowledge API when `NEURONOX_KNOWLEDGE_API_URL` is configured, and falls back to Core's local RAG retrieval when the API is not configured, returns no documents, or raises the adapter's API error.
- Therefore, the Core-to-Knowledge integration is present as a conditional adapter, not guaranteed to be active in every deployment. Runtime configuration and an end-to-end test are still needed to verify it.
- The current `README.md` contains both an older statement that Core is not connected and a later description of integration add-ons. `INTEGRATION_STATUS.md` also describes the earlier pre-adapter state. These documents are stale/inconsistent with the inspected source files.
- The repository's `TEST_RESULTS.md` reports 267 Core tests and 65 Knowledge tests (332 total) from its recorded audit. This audit did not rerun those tests. The report says there was no end-to-end Core-chat-to-Knowledge-API test.
- The Phase 10 archive is an earlier 153-entry package. The Phase 11 archive contains the Phase 10 milestone document plus Phase 11 additions (including RAG evaluation files and a Phase 11 test). The current GitHub source tree is reorganized into `core/` and `knowledge/`, so the absence of a separate Phase 10 ZIP does not mean Phase 10 work is absent.
- The repository already has the Phase 11 ZIP on `phase11-release`. The separate Phase 10 ZIP is not present in the branch root.

## Recommended next actions
1. Keep `phase11-release` as the working release branch; do not replace its source with the older Phase 10 archive.
2. Reconcile the stale README/integration-status wording with the current adapter implementation.
3. Configure `NEURONOX_KNOWLEDGE_API_URL` in a controlled local environment and run a safe, synthetic end-to-end smoke test of Core chat → Knowledge API → page citation.
4. Add an automated integration test for configured API success, API unavailable fallback, and no-approved-evidence abstention.
5. Run the Core and Knowledge test suites again from the current branch and record fresh results.
6. Do not use real patient data or claim clinical validation. The repository documents that its candidate source catalogue is unassessed and not approved for retrieval by default.

## Safety note
The adapter's metadata mapping and citation-grounding behavior deserve code review before clinical use. In particular, do not infer clinician review status solely from a generic label returned by the adapter; confirm that the Knowledge API's approval/review gates and the displayed citation metadata agree.
