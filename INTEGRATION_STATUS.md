# Neuronox Combined Repository — Integration Status

This package combines two independently developed components without flattening their boundaries:

- `core/`: Neuronox application, authentication, consented patient context, safety, clinician-governance response labels, local RAG and model adapters.
- `knowledge/`: country/profession/specialty-aware medical knowledge catalogue, licence-gated downloader/ingestion, page-level citations and read-only search API.

## Important integration boundary

The repositories are co-located in one deliverable, but the Core chat endpoint is **not yet wired to consume the Knowledge REST API**. Core currently uses its own hash-verified local vector index (`core/index.npy`, `core/chunks.json`, `core/index_manifest.json`). The Knowledge service is independently runnable and exposes `/v1/search`, `/v1/sources`, `/v1/taxonomy` and page endpoints. This avoids silently treating two different retrieval scores or review states as equivalent. A tested adapter and end-to-end clinical review workflow remain follow-up work.

## Knowledge status at merge

The uploaded knowledge repository states that it contains 12 candidate sources, all `UNASSESSED`; zero sources are licence-verified, downloaded, ingested or approved for retrieval. Therefore its search API should return no medical evidence until each source passes the documented source, licence, AI-ingestion and clinical-review gates. No books or datasets were downloaded during this merge.

## Safety boundary

- This is a software prototype, not a medical device or clinically validated system.
- AI outputs from Core are labelled as unreviewed drafts; this package does not yet provide a complete doctor portal or verified clinician identity workflow.
- Emergency handling, source approval, licensing and clinical review need qualified human validation.
- Never use real patient data in this prototype.

## Component-level setup

See `core/README.md` and `knowledge/README.md`. Core and Knowledge have separate dependencies and test commands. Start the Knowledge API only on localhost/private network; it is read-only and intentionally has no authentication because Core is expected to own authentication.
