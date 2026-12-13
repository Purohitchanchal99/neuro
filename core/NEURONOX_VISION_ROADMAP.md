# Neuronox — Product Vision and Engineering Roadmap

## North-star vision

Neuronox is a personal healthcare intelligence ecosystem that improves access to safe, understandable, affordable care. It should help people understand health information, prepare for care, navigate to qualified professionals, and retain user-approved context so they do not have to repeat their story at every interaction. It augments clinicians; it does not replace them. When professional care is not immediately reachable, it should help the patient stay as safe and stable as possible using clinician-approved, country-specific guidance while arranging escalation to qualified care. It must not claim autonomous healing or treatment.

The product is not just a chatbot, a diet planner, or a hospital ERP. Its long-term foundation is a governed knowledge repository, consent-aware patient context, specialist workflows, safety controls, clinician review, and country-specific care pathways.

## Product pillars

1. **Personal health context** — user-owned profile and explicitly consented, user-approved memories; freshness checks; view/edit/export/delete; never silently convert user reports into diagnoses.
2. **Neuronox Knowledge Repository** — legally cleared books, guidelines, open datasets and original clinician-authored content; provenance, licence evidence, versioning, jurisdiction, effective dates, page citations and reviewer status.
3. **Specialist intelligence** — Medical Guide, AI Dietitian, Mental Wellness, Emergency Response and Care Navigation, each with its own scope, evidence rules and escalation path.
4. **Safety and trust** — red-flag handling, crisis pathways, refusal when evidence is missing, privacy/security, auditability, evaluations and clinical governance.
5. **Care ecosystem** — later clinician/dietitian/psychologist/hospital directory and referral workflows, appointment handoff and clinician-facing review tools, with consent and local regulation.
6. **Accessible delivery** — multilingual, low-bandwidth, affordable India-first experience, then jurisdiction-specific knowledge packs and regulatory adaptation for other countries.

## Current build status (honest)

- Step 1–3: safety foundation, accounts, consent, profile and memory APIs implemented in the prototype.
- Step 4.1–4.3: encryption/privacy controls, knowledge source registry, ingestion provenance, hash-verified RAG index and fail-closed retrieval code are present.
- Step 4.4: first specialist orchestration layer and consent-aware patient-memory injection are implemented in this build. Routing is deterministic keyword-based and is only a response-focus selector; it is not a clinical classifier.
- Step 4.5: country-wise source discovery catalogue (US/India), India MBBS and dietetics subject maps, explicit AI-ingestion rights gate, guarded CC0 dataset downloader, and replaceable Ollama/OpenAI model adapters are implemented.
- No medical textbook or Indian clinical guideline is bundled or indexed yet. The catalogue is a starter inventory, not an exhaustive global library. OpenStax A&P, NMC/UGC/IGNOU and NIN items remain blocked pending exact rights/permission checks.
- USDA FoodData Central Foundation Foods is catalogued as CC0, but its dataset has not yet been downloaded or imported.
- Local automated tests do not establish live Ollama/OpenAI quality, clinical safety, legal compliance, browser reliability, production security or medical effectiveness.

## Next engineering milestones

### Step 4.6 — Populate country-wise knowledge packs and structured nutrition data
- Obtain written AI-ingestion and commercial-use permission for desired OpenStax/NIN/NMC/other sources, or select title-level public-domain/compatible alternatives.
- Download the USDA CC0 Foundation Foods dataset using the guarded downloader; validate its schema and create a structured nutrition database.
- Build an original Indian foods, recipes, portion sizes and regional names dataset with dietitian review; do not treat USDA values as Indian food-composition data.
- Identify public-domain or licensed NCBI Bookshelf books and use only permitted retrieval services; filter PMC Open Access articles by their individual licences.
- Expand country packs and subject folders only with source/version/licence provenance.

### Step 4.7 — Evidence-aware medical intelligence and clinician supervision
- Route retrieval by specialist, specialty, jurisdiction and effective date.
- Add citation-grounding checks: every material health claim must be traceable to retrieved passages.
- Add abstention thresholds, contradiction/staleness detection and clinician review queues.
- Expand Hindi/Hinglish/English evaluation with clinician-authored expected answers and red-team cases.
- Compare candidate local and external models behind the replaceable provider adapter; no foundation-model training from scratch.

### Step 5 — AI Dietitian MVP (first public-facing specialist)
- Adults only, generally healthy users, India-first food and budget context.
- Build an original, dietitian-reviewed Indian food/recipe/portion dataset and use only properly licensed external datasets.
- Consent-aware food preferences/allergies; explain uncertainty and cite sources.
- No autonomous therapeutic diets for diabetes, kidney disease, pregnancy or complex conditions; route to a registered dietitian/doctor.

### Step 6 — Medical Guide and report education
- Explain common health terms and lab report values only with validated, jurisdiction-specific reference ranges and caveats.
- No diagnosis or medication prescribing/dosing.
- Clinician review and documented test coverage before release.

### Step 7 — Mental Wellness and Emergency Response
- Mental wellness education with crisis detection and professional escalation.
- Emergency response with clinician/dispatcher-reviewed, country-specific protocols; emergency service details re-verified before launch.
- Do not give unverified first-aid or medicine instructions.

### Step 8 — Clinician network and care navigation
- Verified professional profiles, consented sharing, referral/appointment workflows and clinician review portal.
- No claim that a clinician has reviewed a case unless a real authenticated workflow records it.

### Step 9 — Production, governance and expansion
- Independent security testing, privacy impact assessment, QMS/clinical safety processes, accessibility, uptime/backup drills and monitoring.
- India-specific legal/regulatory review before launch; separate country packs and compliance review before international expansion.

## Definition of done for a healthcare feature

A feature is not complete merely because its unit tests pass. It needs: source/licence clearance, clinician review where clinically relevant, evidence-linked evaluation, safety and privacy tests, accessible UX, live integration tests, documented limitations, and a controlled release decision.
