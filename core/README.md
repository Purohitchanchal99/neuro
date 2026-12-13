# Neuronox MVP (no training, open LLM + RAG)

## Run (laptop with internet, 16 GB RAM recommended)
1. Install Ollama from ollama.com, then: `ollama pull qwen2.5:7b`
2. `pip install -r requirements.txt`
3. Put candidate source documents in the relevant `knowledge/` subfolder.
4. Register each document, confirm its exact commercial-use rights, and obtain qualified clinical review (see the Knowledge Repository section below).
5. Run `python source_registry.py list`; then `python ingest.py` (only eligible sources are indexed).
6. Start the app: `uvicorn app:app --port 8000`, then open http://localhost:8000.

## Knowledge folders
- `guidelines/` WHO, ICMR, MoHFW and national guidance
- `openstax/` specific OpenStax titles only after checking the exact title/version licence
- `mbbs/` copyrighted books only after written permission for the intended use

A free download or free-to-read PDF is not automatically licensed for commercial AI ingestion. Answers retain document/page citations.

## Neuronox Knowledge Repository — source rights and clinical review

The `knowledge/` directory is Neuronox's curated source repository. Do not place identifiable patient records here. A source is indexed only after it is registered, commercial-use rights are explicitly confirmed as `yes`, AI/LLM ingestion permission is explicitly confirmed as `granted`, licence or written-permission evidence is recorded, and a qualified reviewer approves the exact file version. Registration alone never grants permission.

Example commands (run from this `neuronics` folder):

```bash
python source_registry.py register --file guidelines/example.pdf --title "Example guideline" --publisher "Publisher" --jurisdiction India --specialty nutrition --edition "2026 edition" --licence-name "Exact licence name" --licence-url "https://publisher.example/licence" --commercial-use yes --ai-ingestion-permission granted --permission-reference "Publisher permission ID or exact licence evidence" --attribution "Required attribution"
python source_registry.py review --file guidelines/example.pdf --status approved --reviewer "Reviewer name" --review-date 2026-12-10
python source_registry.py list
python ingest.py
```

Never mark `commercial-use yes` based only on a free download or assumption. For permission-required sources, wait until permission is granted and documented. OCR output from scanned pages must be checked by a human before clinical approval. The registry records jurisdiction, specialty, edition/date, licence, attribution, reviewer, review date, content hash and source version. If a file changes, it is blocked until re-registered and reviewed again. This is a technical workflow gate, not legal advice or proof of clinical quality.

## Check that basics are understood
`python eval.py` runs 30 basic questions (basic_questions.txt) and writes results.csv.
Doctors rate each answer. Fix gaps by adding better sources, not by training.

## Medical LLM
Check ollama.com/library for the exact MedGemma tag, then:
  `ollama pull <medgemma-tag>`  and  `LLM_MODEL=<medgemma-tag> uvicorn app:app --port 8000`
Test it against `qwen2.5:7b` on the same 50 questions and keep the better one.

## For the funding demo
- `safety.py`: doctors review/extend emergency red flags
- `logs.jsonl`: allow-listed operational metadata only; prompts, replies and clinician comments are not logged
- Change model: `LLM_MODEL=llama3.1:8b uvicorn app:app`

## Not included on purpose
Medicine names and doses. Add later only with doctor supervision and legal advice.


## Accounts, login and sessions (Week 1, Step 2)
All chat and feedback requests now need a logged-in user.

- Register/login/logout from the chat page, or use the API: `POST /auth/register`, `/auth/login`,
  `/auth/logout`, `/auth/logout-all`, `GET /auth/me`, plus `/conversations` (metadata only for now).
- Passwords are hashed with scrypt (standard library). Sessions use a random token in an HttpOnly,
  SameSite=Lax cookie; only the token's hash is stored. Sessions expire after 24 hours absolute or 2 hours of inactivity.
- Settings (environment variables):
  - `NEURONOX_DB` database path (default `neuronox.db`; created owner-only)
  - `NEURONOX_COOKIE_SECURE=0` ONLY for local http testing; keep it on behind HTTPS
  - `NEURONOX_ALLOWED_ORIGINS` comma-separated extra origins allowed to make POST requests
- Never commit `neuronox.db` or `logs.jsonl`.

## Tests
`python -m unittest discover -s tests -t . -v` (no extra packages needed). See TEST_REPORT.md for what
is tested locally, what is only checked statically, and what still needs a run on your machine.


## My Health Data: consent, profile and memory (Week 1, Step 3)
- Two separate consents: **health_data** (diet preferences, allergies, conditions, medicines, health
  preferences) and **conversation_memory** (details from chats that you approve one by one).
  Nothing health-related is stored without the matching consent. Turning a consent off deletes the stored items.
- Everything stored is marked "user reported". Nothing is ever marked clinically verified by the app.
  The assistant can only *suggest* a memory; it becomes a memory only if the user approves it.
- Old items must be reconfirmed before use (180 days for allergies/conditions/preferences, 30 for medicines).
- Users can view, edit, reconfirm and delete items, download all their data (`GET /me/export`) and delete the
  account with all data (`POST /me/account/delete`, needs the password).
- API (all need login): `/me/consents`, `/me/profile`, `/me/memories`, `/me/memory-proposals`, `/me/export`,
  `/me/account/delete`. In the browser use the "My data" button.
- Memory is not yet fed into chat answers (that comes with the Dietitian module). Values are encrypted
  at rest; see SECURITY.md for key setup and migration.


## Step 4 — privacy, encryption and account security

Before first start, generate a keyring **outside this repository**:

```bash
python vault.py generate-keyring --out /absolute/secure/path/neuronox-keyring.json
```

Set `NEURONOX_KEYRING_FILE` and `NEURONOX_DB`, then run:

```bash
python vault.py check
python vault.py migrate
uvicorn app:app --port 8000
```

The application also runs the idempotent migration at startup and sanitizes legacy `logs.jsonl`.
Do not start the app without the keyring. Do not put the keyring in this ZIP, source control,
the database, or ChatGPT. Read `SECURITY.md` before creating a backup, restoring, or rotating keys.

Step 4 adds encrypted profile/memory/proposal/feedback fields, owner-bound AES-GCM ciphertext,
keyed duplicate indexes, encrypted backups and restore, email verification, password reset,
shorter sessions, adult/verified-email gating for health-data consent, owner-scoped feedback,
and metadata-only logging. Unverified accounts can still chat; health-data storage is disabled
until email is verified and an adult age group is declared.

Local email testing: set `NEURONOX_DEV_MAIL=1`; messages appear in the in-memory development
outbox at `/auth/dev-outbox` from localhost only. Production must use SMTP settings from the
environment and verify actual delivery. MFA is not implemented yet.

**Not production-ready:** the RAG/Ollama pipeline still needs live validation; actual SMTP,
browser, HTTPS, load, concurrency, key recovery and restore drills must be tested on the target
machine. Never use real patient data in this prototype.


## Windows PowerShell setup (local verification only)

Use Python 3.11 or 3.12 for the most predictable ML-package installation. Open PowerShell in this `neuronics` folder:

```powershell
py -3.11 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

# Keep the encryption keyring outside this project folder.
New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\Neuronox\secrets" | Out-Null
python vault.py generate-keyring --out "$env:LOCALAPPDATA\Neuronox\secrets\neuronox-keyring.json"

$env:NEURONOX_KEYRING_FILE = "$env:LOCALAPPDATA\Neuronox\secrets\neuronox-keyring.json"
$env:NEURONOX_DB = "$PWD\neuronox.db"
$env:NEURONOX_COOKIE_SECURE = "0"       # local HTTP only; use secure cookies behind HTTPS
$env:NEURONOX_DEV_MAIL = "1"             # local test outbox only; never use in production
$env:NEURONOX_PUBLIC_URL = "http://127.0.0.1:8000"

python vault.py check
python vault.py migrate
uvicorn app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. Local development emails are visible at `/auth/dev-outbox` from the same computer. This is a test outbox, not delivery to a real inbox.

To enable RAG, install and start Ollama separately, pull a model (for example `ollama pull qwen2.5:7b`), put only licensed/permissioned documents under `knowledge/`, then run `python ingest.py`. The embedding model is downloaded by `sentence-transformers` on first index build/use. Set `NEURONOX_EMBEDDING_MODEL` to the same model for ingestion and app startup.

## Separate governed Knowledge API integration

Start the Knowledge service on its private/local interface, then set `NEURONOX_KNOWLEDGE_API_URL=http://127.0.0.1:8780` before starting Core. Core will first retrieve approved, ingested pages from `/v1/search` and `/v1/sources/{source_id}/pages/{page_no}`. If the API is unavailable or returns no usable evidence, Core falls back to its separately built local RAG index. It never bypasses fail-closed source, licence or approval checks.

Successful chat replies include `source_details`, `evidence_citations`, and `citation_grounding`. The grounding field is only a conservative lexical support check; it does not prove clinical correctness and is not a clinician approval.

## Step 4.2 — Knowledge repository controls
- `source_registry.py` maintains `knowledge/sources.json`; registration defaults to `pending` and `commercial_use=unknown`.
- Indexing accepts only approved sources with explicit commercial-use clearance and a matching SHA-256 digest.
- Each indexed chunk retains source ID, title, publisher, jurisdiction, specialty, edition, licence, reviewer, review date, version, and page reference.
- Chat API keeps the existing `sources` page citations and additionally returns `source_details` metadata for traceability.
- This is a local prototype control. It does not establish that a licence is legally sufficient or that clinician review is adequate.

## Step 4.3 — RAG index integrity and retrieval
- `NEURONOX_EMBEDDING_MODEL` selects the embedding model for both ingestion and query-time retrieval; the model is recorded in the manifest.
- Index, chunks and manifest are written via temporary files, with the manifest replaced last.
- The loader verifies file SHA-256 hashes, manifest schema, chunk/vector counts and embedding dimensions before serving retrieval.
- Partial, tampered, outdated or model-mismatched indexes fail closed; rebuild with `python ingest.py` after changing the embedding model or upgrading from a Step 4.2 index.
- Retrieval is isolated in `rag.py` and has deterministic tests that do not require downloading a model.
- Source registration always starts as pending. A separate review action with a named reviewer is required to approve a source; re-registering a changed document returns it to pending.

## Step 4.4 — Consent-aware specialist intelligence (prototype)
- `intelligence.py` adds bounded specialist modes: Medical Guide, AI Dietitian, Mental Wellness and Care Navigation.
- Routing currently uses conservative keyword matching; ambiguous or overlapping requests fall back to Medical Guide. This is not a clinical classifier.
- Only current, user-approved memories allowed by the existing consent layer are passed to the model. Stale memories and pending proposals are excluded. Context is labelled user-reported, not clinically verified.
- Dietitian memory context is limited to diet preferences, allergies, health preferences and conditions; other modules receive only their allow-listed categories.
- The chat response reports the selected specialist key and count of memories used, not the memory values.
- See `NEURONOX_VISION_ROADMAP.md` for the full ecosystem roadmap and honest remaining work.


## Step 4.5 — Country-wise medical knowledge catalogue and model adapters

- `knowledge/catalog.json` records the first US and India country packs, the NMC MBBS phase/subject map, and an India dietetics/nutrition subject taxonomy. This is a curated starter catalogue, not an exhaustive inventory of every available textbook.
- `python source_catalog.py list` lists candidate sources and rights status. `python source_catalog.py eligible` lists only items with explicit commercial and AI-ingestion clearance.
- `source_registry.py` now has a second, separate AI/LLM ingestion permission gate. A CC licence or a free PDF does not automatically override title-specific AI-ingestion restrictions.
- `download_public_data.py usda-fooddata-central-foundation-foods-2026-10` is a guarded downloader for the USDA CC0 Foundation Foods dataset. It only downloads catalogued sources with explicit rights clearance, restricts the host, bounds archive size and safely extracts ZIP files. The dataset has not been downloaded in this cloud build; the downloader is tested with mocked HTTP responses.
- `llm_provider.py` supports local Ollama by default and an opt-in OpenAI Responses API adapter. Set `NEURONOX_LLM_PROVIDER=openai`, `OPENAI_API_KEY`, `OPENAI_MODEL`, and `NEURONOX_ALLOW_EXTERNAL_MODEL=1` only after privacy/data-processing review. External patient memory is withheld by default; sharing it requires a separate explicit `NEURONOX_ALLOW_EXTERNAL_PATIENT_CONTEXT=1`. `store:false` is sent to the Responses API.
- ChatGPT app subscription and API billing are separate. Neuronox uses a server-side API key for OpenAI API access, not a ChatGPT account password.
- No medical books were bundled or indexed in Step 4.5. OpenStax A&P's specific reuse notice prohibits LLM ingestion without prior written permission; NIN DGI 2024 requires written permission for electronic storage in a product; other titles are held pending title-level licence checks.
- See `KNOWLEDGE_LIBRARY_PLAN.md` and `MODEL_PROVIDERS.md`.

## Step 4.7 — clinical governance hardening

Non-emergency model outputs are labelled as unreviewed AI drafts and the API explicitly marks clinician approval as required. Page-level evidence provenance is returned where available, with retrieval similarity clearly distinguished from clinical confidence. Chat history is restricted to `user` and `assistant` roles to prevent client-side system/developer prompt injection, and request sizes are bounded. See `CLINICAL_GOVERNANCE_STEP_4_7.md` for scope and limitations.
