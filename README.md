# Neuronox Complete — Core + Medical Knowledge Library

This repository contains two separately maintained components:

- `core/` — application, authentication, consented patient context, safety, model provider and local RAG.
- `knowledge/` — source catalogue, licence and clinical-review gates, ingestion, page-level citations and read-only REST API.
- `INTEGRATION_STATUS.md` — current integration state and known limitations.

## Quick start

Use Python 3.11 or 3.12. Follow each component README. Core requires its encryption keyring and environment configuration. Knowledge is installed separately with `pip install -e .` from `knowledge/`.

### Start Knowledge API

```powershell
cd knowledge
python -m pip install -e .
neuronox-kb init
neuronox-kb serve
```

### Start Core

In a second terminal, follow `core/README.md` for keyring, dependencies, model provider and startup configuration.

To enable the Knowledge API adapter, set `NEURONOX_KNOWLEDGE_API_URL` to the private/local Knowledge API base URL (for example `http://127.0.0.1:8780`). If it is unset, Core uses its local hash-verified RAG index. If the API errors or returns no documents, Core currently falls back to local RAG. This adapter path has unit-level coverage, but the repository does **not** yet contain a complete end-to-end Core chat → Knowledge API → rendered citation test. See `INTEGRATION_STATUS.md`.

The Knowledge API is unauthenticated and must remain bound to localhost or a trusted private network; do not expose it publicly.

## Tests

Core:
```bash
cd core
python -m unittest discover -s tests -t . -v
```

Knowledge:
```bash
cd knowledge
PYTHONPATH=src python -m unittest discover -s tests -v
```

The committed `TEST_RESULTS.md` is a historical result, not a claim that tests were rerun on every later commit. Run both suites on the current branch before release.

## Product scope and safety

Neuronox's first MVP is an India-first Medical Guide for health-term/report education, consultation preparation and safe escalation. It should augment clinicians, not replace them. Diagnosis, prescriptions, medicine dosing and therapeutic diets remain outside the MVP until separate evidence, governance and qualified clinical workflows exist.

Only sources that pass the Knowledge component's source, licence, AI-ingestion and clinical-review gates can be retrieved. The current catalogue status is documented in `INTEGRATION_STATUS.md`; do not assume that candidate sources are approved or that a non-empty codebase means a populated medical knowledge base.

## Next engineering gates

1. Prove the Core ↔ Knowledge API path with a synthetic end-to-end test and citation assertions.
2. Calibrate retrieval relevance separately for the Knowledge API's BM25 scores and Core's local embedding scores; these score scales must not be compared as if equivalent.
3. Remove any inferred clinician-review metadata; display reviewer/date only when the Knowledge API supplies verified values.
4. Approve and ingest a small, legally cleared India source set with qualified review.
5. Add English, Hindi and Hinglish clinician-authored evaluation cases.
6. Complete security, privacy, reliability and clinical validation before any public medical use.

Never use real patient data in this prototype and never claim clinical validation without documented qualified evaluation.
