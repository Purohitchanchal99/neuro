# Neuronox MVP Implementation Plan

## Product decision

Neuronox is a governed medical guidance and care-navigation assistant. It augments qualified clinicians; it does not replace them, diagnose by authority, prescribe medicines or deliver unsupervised treatment.

The first public-facing MVP should be an **India-first Medical Guide** with limited, carefully defined capabilities.

## MVP scope

### Included

- Explain common medical terms and report values using approved, jurisdiction-specific sources.
- Help patients prepare symptoms, questions and documents for a consultation.
- Compare the user's description with general care-navigation guidance; do not create a diagnosis.
- Detect emergency and crisis red flags and direct the user to local emergency services or a qualified professional.
- Return page-level citations, source version, licence/review status and explicit limitations.
- Support English, Hindi and Hinglish where clinically evaluated.
- Allow verified clinician review of selected response patterns.
- Enable consented handoff summaries for a clinician or healthcare service.

### Excluded from the MVP

- Autonomous diagnosis or final clinical decisions.
- Medicine selection, dosage or treatment plans.
- Therapeutic diets for pregnancy, diabetes, kidney disease or complex conditions.
- Claims that a clinician has reviewed an individual case without a recorded authenticated workflow.
- Real patient data for public/demo model requests until privacy, security and regulatory reviews are complete.

## Implementation sequence

### Phase 1: Evidence pipeline

1. Select approved India sources and complete title-level rights checks.
2. Register, hash and clinically approve exact document versions.
3. Build and verify the Knowledge retrieval index.
4. Connect the Core chat service to the Knowledge API through a tested adapter.
5. Add retrieval metadata and citation validation to every material health claim.

### Phase 2: Medical Guide MVP

1. Define bounded intents: report education, common-term explanation, consultation preparation and care navigation.
2. Route requests by specialty and India jurisdiction.
3. Reject unsupported or conflicting evidence through abstention rules.
4. Add emergency and crisis escalation paths reviewed by qualified clinicians.
5. Build an authenticated clinician review queue for candidate responses.

### Phase 3: Evaluation and safety

1. Create clinician-authored English, Hindi and Hinglish test sets.
2. Red-team hallucination, unsafe advice, source contradiction and crisis handling.
3. Verify citations against source pages.
4. Test emergency escalation and unsupported-claim refusal before launch.
5. Record the model/provider, sources, prompt version and evaluation outcome for each release.

### Phase 4: Controlled beta

1. Invite a small clinician and patient test panel.
2. Keep core data locally or in a reviewed secure environment.
3. Run privacy, security, availability and backup drills.
4. Obtain the required India-specific legal and clinical governance decisions.
5. Use the beta to improve the product; do not present it as a clinically validated product before evidence supports that claim.

## Country expansion

Countries should use independent knowledge packs containing:

- Jurisdiction-specific guidelines and source licences.
- Emergency numbers and escalation workflows.
- Local professional and training terminology.
- Effective dates and superseded-source handling.
- Clinician reviewer requirements.
- Language and accessibility adaptations.

A country pack must not be assumed valid for another country.

## Definition of done

A healthcare feature is complete only after:

- Rights and licence evidence are documented.
- Clinically relevant output is reviewed by qualified humans.
- Citations are testable and source-grounded.
- Safety, emergency, privacy and abuse cases pass evaluation.
- Uncertainty and unsupported claims are handled correctly.
- Security and operational controls are verified.
- Release documentation records exactly what is and is not supported.
