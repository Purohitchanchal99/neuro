# Neuronox model provider architecture

Neuronox owns the patient context, safety layer, specialist routing, source registry, retrieval, evidence checks and clinician review. The language model is a replaceable text-generation component, not the medical brain or source of truth.

## Supported adapters

- `ollama` — default local model endpoint (`OLLAMA_URL`, `LLM_MODEL`).
- `openai` — OpenAI Responses API (`OPENAI_API_KEY`, `OPENAI_MODEL`, optional `OPENAI_API_URL`).

Select with `NEURONOX_LLM_PROVIDER=ollama|openai`. The OpenAI adapter is deliberately disabled unless `NEURONOX_ALLOW_EXTERNAL_MODEL=1` is set. It sends `store:false` in Responses API requests. Patient-specific context is removed from outbound requests unless `NEURONOX_ALLOW_EXTERNAL_PATIENT_CONTEXT=1` is separately set.

These flags are technical safeguards, not a substitute for privacy impact assessment, data-processing terms, security review, clinical governance or applicable health-data law. Do not enable external processing of real patient data until those reviews and the required contractual safeguards are complete. Keep API keys on the server in a secrets manager; never put them in browser code.

ChatGPT subscriptions and API billing are separate. Neuronox's server integration uses an API key and API billing/credits, not a user's ChatGPT app login or password.

## Current limitations

- Only text generation is wired through these adapters. Embeddings remain a separate local sentence-transformers component.
- No provider is permitted to bypass Neuronox's retrieval and safety gate.
- A model response is not a clinician's approval. Clinical review must be a separate authenticated workflow.
- No live external API call is performed by the automated tests; tests mock provider HTTP responses.
