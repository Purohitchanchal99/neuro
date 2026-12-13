# Neuronox curated knowledge repository

Place source documents in the relevant subfolder. Do not put identifiable patient records here.

Every document must be registered in `sources.json` using `python source_registry.py register ...`.
Registration defaults to blocked. Only documents with confirmed commercial-use rights (`yes`), explicit AI/LLM ingestion permission (`granted`), documented licence/permission evidence, qualified reviewer approval, and an unchanged SHA-256 digest can be indexed by `python ingest.py`.

A public download or free-to-read PDF is not automatically cleared for commercial AI ingestion. Check each exact document and version. See the root README for commands and the source governance workflow.

## Country-wise source discovery

`catalog.json` is the discovery index for country packs. It separates:

- curriculum mapping (which subjects a country teaches),
- public availability / download format,
- copyright and commercial-use status,
- explicit permission for AI/LLM ingestion,
- clinical/dietitian review status.

Inspect it with:

```bash
python source_catalog.py list
python source_catalog.py eligible
```

`eligible` intentionally returns no items until an exact title/version has explicit AI-ingestion permission and commercial-use clearance. The source registry adds a second gate: exact file hash, licence evidence, and named reviewer approval. Do not bypass either gate.

### Current high-priority rights cautions

- OpenStax *Anatomy and Physiology* is free to read and its page describes CC BY reuse for book text, but the same page's specific reuse notice expressly prohibits LLM/generative-AI ingestion without prior written permission. Do not ingest this book until OpenStax grants written permission for the intended AI product use.
- NMC CBME 2024 is the curriculum map for the India MBBS pack; its PDF is recorded as metadata only pending reuse/AI-ingestion permission.
- ICMR-NIN *Dietary Guidelines for Indians 2024* expressly says electronic storage/reproduction for creating a product requires prior written NIN permission.
- IFCT 2017, NVIF, and RDA/EAR resources are recorded as high-priority licensing requests, not assumed open datasets.
- IGNOU/eGyanKosh and UGC curriculum PDFs are discoverable resources; item-level reuse rights must be checked before product ingestion.

A file being online, downloadable, government-published, or free for students does not automatically grant permission for commercial AI ingestion.
