# Neuronox Phase 11 — Release handoff

This branch is reserved for the Phase 11 grounded-RAG/local-model handoff.

## Package status
The Phase 11 package archive is named `neuronox_phase11_grounded_rag_local_model.zip` and contains the Neuronox application source, local SQLite development database, knowledge-source registry, RAG evaluation templates, and documentation.

**Important:** The ZIP archive itself has not been uploaded in this commit. This note is a handoff marker only, not the source-code release.

## Validation and limitations
The execution audit previously recorded 344 passing tests and successful Python compile/frontend syntax checks. Local Ollama and sentence-transformers inference were not available in that audit environment. No approved clinical knowledge source was available for a live medical RAG index. The included source material must not be treated as clinically validated or cleared for commercial AI ingestion.

Before any clinical use:
- verify each source's licence and intended-use permissions;
- obtain qualified clinician review for the exact source version;
- run the local model and RAG evaluation on the target machine;
- keep patient-identifiable data out of the knowledge repository.

## Next step
Upload the actual ZIP/source tree to this branch, then review the diff and open a pull request. Do not merge into `main` until the release contents and validation are reviewed.
