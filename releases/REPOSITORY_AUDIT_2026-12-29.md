# Neuronox Repository Audit — 2026-12-29

## Scope

Inspected the `phase11-release` tree, Core adapter/application and tests, Knowledge API/library/policy, repository documentation, and local Phase 10/Phase 11 archives. This was a source inspection; no tests were run as part of this audit and no clinical validation was performed.

## Repository and phase findings

- The GitHub branch contains the current source tree under `core/` and `knowledge/`; the Phase 11 ZIP is also present.
- The local Phase 10 and Phase 11 ZIPs each contain 153 ZIP entries. Comparing regular files by SHA-256: Phase 10 has 137 files and Phase 11 has 140; Phase 11 adds `PHASE11_GROUNDED_RAG_LOCAL_MODEL.md`, `benchmarks/phase11_rag_template.jsonl`, `eval_rag.py`, `rag_evaluation.py`, `tests/test_phase11_grounded_rag.py`, and runtime data files; five common files differ. The Phase 11 archive includes Phase 10-era content. Do not replace the current GitHub source with the older Phase 10 ZIP.
- The absence of a separate Phase 10 ZIP at the GitHub branch root does not mean Phase 10 work is absent from the later source lineage.

## Confirmed integration behavior

- `core/knowledge_client.py` calls Knowledge API search and then fetches the cited page.
- `core/app.py` invokes this adapter when `NEURONOX_KNOWLEDGE_API_URL` is set; otherwise it uses the local RAG index. On handled adapter errors or no API documents, it falls back to local RAG.
- Knowledge's `library.py` applies an approved-source SQL filter requiring approved retrieval state, ingested content, verified licence/source, reviewed clinical status, A/B permission tier, commercial use and AI-ingestion permission.
- The current unit tests mock the API response; they do not provide an end-to-end Core chat → live Knowledge API → user-visible citation test.
- The committed `TEST_RESULTS.md` records 267 Core + 65 Knowledge tests (332 total) on 2026-12-13. These are historical results and were not rerun in this audit.

## High-priority defects/risks

1. **Uncalibrated retrieval score comparison.** Knowledge API returns BM25-derived scores; Core compares the returned number against `MIN_SCORE = 0.78`, a threshold also used for local embedding retrieval. The two score scales are not calibrated as equivalent. This can incorrectly classify API retrieval as strong. Establish a separate BM25 threshold using a representative labelled evaluation set before treating API results as sufficiently relevant.
2. **Inferred clinician reviewer metadata.** The adapter currently sets `reviewer` to the generic string `reviewed source`, even though Knowledge API's citation response exposes review status but not the individual reviewer/date in the inspected public citation. This risks implying a named human review that is not actually represented. Remove the hardcoded reviewer label; show reviewer/date only when real, verified metadata is exposed by the API.
3. **Fallback semantics need explicit testing.** API errors/no-results trigger local RAG fallback. Verify the local index has its own complete provenance and approval gates; test API success, outage, no-approved-source, and fallback behavior.
4. **No live end-to-end citation test.** Add a synthetic test covering Core chat through Knowledge API search and page fetch, and assert the actual user-visible source/citation payload.
5. **Documentation drift.** README and integration status had contradictory statements. They have now been reconciled to describe the adapter as present but conditional and not end-to-end verified.

## Safe next sequence

1. Calibrate BM25 retrieval against labelled English/Hindi/Hinglish queries and keep its threshold separate from local embedding scores.
2. Correct the reviewer metadata mapping and add regression tests.
3. Add live local end-to-end integration tests using synthetic fixture sources only.
4. Rerun both component suites from this branch and publish fresh results.
5. Inspect the active Knowledge registry and approve only a small India source set after documented licensing and qualified clinical review.
6. Only then prepare a controlled demo; do not use real patient data or claim clinical validation.
