# Neuronox Medical Knowledge Library (Phase 1)

A **licence-gated, country- and profession-wise registry, ingestion pipeline and read-only search API** for freely
available medical textbooks, guidelines and datasets. It is the verified knowledge foundation that the separate
**Neuronox Core Engine** will consume.

This repository deliberately contains **no chatbot, no medical decision engine, no authentication and no patient memory.**

## Status in one paragraph
All machinery is implemented and tested (65 automated tests passing). The shipped catalogue holds **12 candidate
sources, all `UNASSESSED`**: none is licence-verified, downloaded, ingested or approved, so **nothing is retrievable**.
That is intentional: licence verification needs a human reading each licence page, and this repo does not pretend otherwise.
See `docs/IMPLEMENTATION_REPORT.md` for exactly what is done, tested and pending.

## Core rules (enforced in code, SQL triggers and tests)
1. A source may be **downloaded or ingested only if** tier is A/B, licence is verified *with evidence* (URL, verifier, date,
   notes, stored copy of the licence page + its SHA-256), `commercial_use_allowed` and `AI_ingestion_allowed` are explicitly `true`,
   the source itself is verified, and a `download_url` is recorded. Free-to-read alone is never enough.
2. **Nothing is retrievable by default.** Retrieval additionally needs clinical review = `reviewed` and `approved_for_retrieval`.
   SQLite triggers reject approval when any gate is missing. Unapproved sources look identical to unknown ones in the API.
3. Four separate statuses: *source verified*, *licence verified*, *clinically reviewed*, *approved for retrieval*.
4. Free-to-read material (`access_class = free_to_read_only`) is kept separate from commercially reusable material
   (`access_class = reusable`); the pipeline stores only the latter.
5. Never bypasses paywalls, DRM or encryption; never silently overwrites a file; never contacts an unverified source.

## Install
```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .            # runtime dependency: pypdf only
pip install -e ".[dev]"     # adds pytest + reportlab for the test-suite
neuronox-kb init            # creates data/neuronox_knowledge.sqlite from catalog/sources.json
```

## Daily use
```bash
neuronox-kb list --why              # which sources are blocked and why
python scripts/download_and_verify.py   # ONE command: sync, download eligible, verify checksums, ingest, reports
neuronox-kb serve                   # read-only REST API on http://127.0.0.1:8780/v1
neuronox-kb search "hypertension"   # approved knowledge only
```
`download_and_verify.py` (also `.sh` / `.ps1`) needs internet access. With the shipped catalogue it downloads nothing
until you record licence evidence — see `docs/OPERATIONS.md` for the exact human workflow.

## Tests
```bash
python -m unittest discover -s tests          # stdlib; works without pytest
pytest                                         # also works if pytest is installed
```
Tests use synthetic fixtures and a local HTTP server; they never touch the internet or real sources.

## Layout
```
catalog/      sources.json (curated, git-audited), licence_evidence/, registry_snapshot.json (generated)
datasets/     reserved for verified datasets (Phase 2+)
knowledge/    India/ USA/ Shared/  -> <country>/<profession>/<source_id>/<file> (only gate-passing downloads)
src/neuronox_knowledge/   library, API, CLI, pipeline, country plugins
schemas/      published JSON Schemas (generated; a test guards against drift)
docs/         architecture, licence policy, API contract, Core integration, operations, reports
tests/  scripts/  data/ (SQLite)
```
Further reading: `docs/ARCHITECTURE.md`, `docs/LICENCE_POLICY.md`, `docs/API_CONTRACT.md`,
`docs/INTEGRATION_NEURONOX_CORE.md`, `docs/COUNTRY_PLUGINS.md`, `docs/OPERATIONS.md`.
