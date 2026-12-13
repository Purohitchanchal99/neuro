# Licence policy

| Tier | Meaning | Stored by pipeline? |
|---|---|---|
| A | Free access and explicitly reusable | Yes, only after verification with evidence |
| B | Open licence permitting commercial AI ingestion | Yes, only after verification with evidence |
| C | Free to read, reuse permission unclear | No (catalogue/link-out only) |
| D | Permission required | No, until written permission is obtained and recorded |
| E | Not permitted | No |
| UNASSESSED | Listed candidate, not yet assessed | No |

## Evidence required before tier A/B is accepted
`licence_url`, `licence_verified_by`, `verification_date`, `licence_notes` (>= 20 chars: what was checked and where),
`licence_snapshot_sha256` (a saved copy of the licence page stored in `catalog/licence_evidence/<source_id>/`),
licence name, and explicit `commercial_use_allowed=true` **and** `AI_ingestion_allowed=true`.
`neuronox-kb licence-verify` records all of this and refuses to save an incomplete record.

## Rules
* A free PDF is not automatically usable for commercial AI training, indexing or redistribution.
* Non-commercial (NC) or no-derivatives (ND) terms are treated as blocking commercial AI use until a human decides otherwise.
* Third-party material inside an open book (figures, images) needs separate checking.
* Downloaded files are git-ignored unless `redistribution_allowed` was verified; attribution text and licence are written to a
  `.provenance.json` next to every file and returned in every API citation.
* Phase 1 shipped values in `licence` for candidates are *claims to verify*, not findings.
* This policy is an engineering control, not legal advice; have counsel review before commercial launch.
