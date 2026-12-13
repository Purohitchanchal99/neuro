# Neuronox Core — Step 4.7 Clinical Governance Hardening

## What changed

1. **AI drafts are explicitly labelled.** Every non-emergency model-generated answer begins with a notice that it is an AI draft and has not been reviewed or approved by a doctor. The API marks it `draft_requires_clinician_review`, `doctor_approval_required: true`, and `patient_ready: false`.
2. **Evidence provenance is exposed page-by-page.** The API now returns deduplicated `evidence_citations` with source ID, title, citation, page, jurisdiction, specialty, reviewer, review date, and source version when those fields exist.
3. **Evidence status is not confused with clinical confidence.** The API distinguishes no approved evidence, weak retrieval match, incomplete provenance, and retrieved evidence with provenance. It explicitly reports that vector similarity is not clinical confidence.
4. **Chat-history role injection is blocked.** Client-supplied history accepts only `user` and `assistant` roles; `system` and `developer` messages are rejected by request validation.
5. **Input sizes are bounded.** Chat message/history content and history item count have explicit limits to reduce abuse and prompt payload risk.

## Important limits

- This is governance metadata and a draft-labeling layer, **not a completed doctor-review portal or clinical approval workflow**. Reviewer assignment, secure review queue, approval/rejection, signature, and audit history remain to be implemented.
- Retrieval similarity is not a calibrated probability and must never be interpreted as medical correctness.
- Keyword safety checks and automated evaluation are not a substitute for clinician-led validation.
- No claim of regulatory clearance, clinical validation, diagnostic accuracy, or production readiness is made.
- The knowledge base remains empty/unapproved until the separate knowledge repository has rights-cleared, clinically reviewed materials. Do not enable patient-facing medical use on this build.

## Verification

Run:

```bash
python -m unittest discover -s tests -q
```

Step 4.7 result in this workspace: **267 tests passed**. This is a local unit/integration test result only; it does not verify live model providers, real clinical performance, production deployment, or external service integrations.
