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
