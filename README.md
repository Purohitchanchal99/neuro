# Neuronox Complete — Core + Medical Knowledge Library

This is a combined delivery of the two supplied repositories. The components remain separate so they can be tested and versioned independently.

## Folder map

- `core/` — application, safety, patient consent/memory, local RAG and model providers.
- `knowledge/` — licence-gated medical source registry, country/profession taxonomy, ingestion pipeline and read-only search API.
- `INTEGRATION_STATUS.md` — exact integration status and known limitations.

## Quick start

Use Python 3.11 or 3.12. Follow the component README files carefully. Core requires an encryption keyring and environment variables before starting. Knowledge can be installed separately with `pip install -e knowledge` (or from inside `knowledge/`, `pip install -e .`).

### Start the Knowledge API (PowerShell)

```powershell
cd knowledge
python -m pip install -e .
neuronox-kb init
neuronox-kb serve
```

### Start Core (second terminal)

Follow `core/README.md` for keyring generation, environment variables, dependencies, Ollama setup and `uvicorn app:app --port 8000`.

**Note:** the Core chat endpoint is not yet connected to the Knowledge API. They are bundled together, but the two retrieval pipelines are still separate. See `INTEGRATION_STATUS.md`.

## Tests

Core:
```bash
cd core
python -m unittest discover -s tests -t . -v
```

Knowledge:
```bash
cd knowledge
python -m unittest discover -s tests -v
```

Knowledge's `pytest` suite is an optional additional check if pytest is installed.

## Product vision

Neuronox is designed as a governed medical guidance and care-navigation assistant for patients who cannot immediately reach a doctor. It should help people understand health information, prepare for care and navigate to qualified professionals. It augments clinicians and must not replace them, diagnose by authority, prescribe medicines or provide unsupervised treatment.

The recommended first MVP is an India-first **Medical Guide** focused on report and term education, consultation preparation and safe escalation. It should use only permissioned, clinically reviewed sources and return page-level citations. Diagnosis, prescriptions and therapeutic diets remain outside the MVP until separate evidence, governance and clinical workflows are established.

Country-specific knowledge, emergency pathways and professional roles should be maintained as independent packs rather than copied assumptions. The detailed build sequence is in `MVP_IMPLEMENTATION_PLAN.md`; the existing feature goals are in `core/NEURONOX_VISION_ROADMAP.md`.

## What is implementable next

1. Connect Core chat to the Knowledge REST API and add a tested citation-validation layer.
2. Register and ingest a small, legally cleared India source set.
3. Add English, Hindi and Hinglish clinician-authored evaluation sets.
4. Expand emergency/crisis escalation and abstention tests.
5. Add a clinician review workflow for approved responses.
6. Run a limited controlled beta with qualified clinicians and no unsupported public medical claims.

The current repository is a strong prototype foundation, but source documents are not yet bundled or verified. The Core and Knowledge APIs are also not yet connected. These are the highest-priority engineering and governance tasks before public medical use.

## Implemented integration addons

- Core can retrieve evidence from the governed Knowledge REST API through `NEURONOX_KNOWLEDGE_API_URL` and fall back to the local verified RAG index.
- The Knowledge API remains restricted to sources that are approved, ingested, licensed and clinically reviewed.
- Chat responses now expose conservative lexical citation-grounding metadata alongside source and provenance details.
- The existing licence-gated downloader preserves checksums, licence snapshots, provenance JSON and refuses overwrite or unapproved downloads.
