# Operations runbook (human steps)
1. `neuronox-kb list --why` – see candidates and blockers.
2. Open the source's real licence page. Decide the tier. If commercial AI ingestion is not clearly permitted, stop (tier C/D/E).
3. Record evidence (internet needed for `--fetch`; otherwise save the page yourself and use `--snapshot-file`):
   ```bash
   neuronox-kb licence-verify <source_id> --tier B --licence-name "CC BY 4.0" \
     --licence-url <licence page> --verified-by "<your name>" \
     --notes "Read licence page on <date>; CC BY 4.0 permits commercial use and text/data mining; figures on pp. X-Y are third-party." \
     --commercial yes --ai yes --redistribution yes --attribution yes \
     --attribution-text "<required credit line>" --download-url <https file URL> --fetch
   ```
4. Confirm the document is the authentic publisher edition, then `neuronox-kb source-verify <source_id> --by "<name>"`.
5. `python scripts/download_and_verify.py` – downloads, hashes, verifies, ingests, regenerates reports.
   Optional: pin `expected_checksum_sha256` in the catalogue for reproducible re-downloads.
6. A qualified clinician reviews, then `neuronox-kb review <source_id> --status reviewed --reviewer "Dr ..."`.
7. `neuronox-kb approve <source_id>` (refused unless every gate passes and the document is ingested). `revoke` undoes it.
8. Commit `catalog/` changes (they are the audit trail). `neuronox-kb reports` refreshes the audit report.
Retry policy: 4 attempts, exponential back-off (1s, 2s, 4s) for network errors, 408/425/429 and 5xx; other 4xx fail immediately.
All attempts are in `download_log`; state changes in `audit_log`.
