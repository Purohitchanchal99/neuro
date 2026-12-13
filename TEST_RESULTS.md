# Combined package verification (cloud sandbox)

Date: 2026-12-13

- Core: **267 tests passed** (`python -m unittest discover -s tests -t . -v`).
- Knowledge: **65 tests passed** (`PYTHONPATH=src python -m unittest discover -s tests -v`).
- Total component tests passed: **332**.

The Knowledge tests were run with `PYTHONPATH=src` because the sandbox had no network access to install its declared build dependency. This validates the source-tree test suite, not a clean end-user installation. Core and Knowledge were tested separately; no end-to-end Core-chat-to-Knowledge-API test exists yet.

No external model calls, live medical source downloads, SMTP delivery, or clinical validation were performed. The knowledge catalogue still contains only unassessed candidate sources; no medical material is approved for retrieval by default.
