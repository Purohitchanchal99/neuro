# Neuronox Step 4 — Security and Operations

## Scope and status

This document describes the Step 4 implementation in this build. It is a security foundation, **not a production-readiness certification**. Obtain an independent security review, clinician review and legal/privacy review before handling real patient data.

## Encryption key setup

1. Install dependencies: `pip install -r requirements.txt`.
2. Generate a keyring outside the repository and database directory:

   ```bash
   python vault.py generate-keyring --out /absolute/secure/path/neuronox-keyring.json
   ```

3. Set `NEURONOX_KEYRING_FILE` to that absolute path before running migration or starting the app:

   ```bash
   export NEURONOX_KEYRING_FILE=/absolute/secure/path/neuronox-keyring.json
   python vault.py check
   ```

The keyring contains a 256-bit AES-GCM key, a keyed-HMAC index key and a key identifier. The keyring is never stored in SQLite. The generated file is created with owner-only permissions where supported. Keep a separate encrypted/offline recovery copy. Do not send it in chat, commit it, email it, or include it in a project ZIP.

For production, use a managed secret store/KMS and tightly scoped service identity rather than a developer's local key file. Environment variables should reference the secret injection mechanism, not contain secrets in source control.

## Existing Step 3 data migration

Set `NEURONOX_DB` to the existing database path and configure the keyring first. Then run:

```bash
python vault.py migrate
```

The migration:
- creates an encrypted pre-migration SQLite backup (`*.nxb`) before changing an on-disk database containing plaintext health/profile values;
- encrypts memory values, assistant proposals, display names and age groups;
- replaces plaintext duplicate keys with keyed HMAC indexes;
- verifies every encrypted field can be decrypted with the configured key;
- records schema version 4 and commits changes in one SQLite transaction;
- rolls back data changes if verification fails.

The application also runs the idempotent migration before serving requests. Do not delete the pre-migration encrypted backup until the migrated database and a separate restore test have been verified.

## What is encrypted

AES-256-GCM authenticated encryption is used for:
- profile display name and age group;
- structured memory values;
- assistant memory proposals;
- free-text feedback/clinician comments.

Ciphertext authentication is bound to the owner ID, table, row ID and field name. Moving ciphertext to another user/row/field will fail authentication. Duplicate detection uses keyed HMAC indexes, not plaintext values.

Other account metadata such as email address, timestamps, categories, consent state and audit metadata remains in SQLite. Passwords are stored as scrypt hashes; session and email-action tokens are stored as hashes.

## Key rotation

Run only after a verified backup and successful plaintext migration:

```bash
python vault.py rotate --out /absolute/secure/path/neuronox-keyring-rotated.json
```

The rotation command:
- creates an encrypted pre-rotation backup;
- writes a combined keyring containing old and new encryption keys before touching the database;
- changes the active key and HMAC index key;
- re-encrypts all stored encrypted fields and recalculates indexes in a transaction.

After successful completion, point `NEURONOX_KEYRING_FILE` at the new combined keyring and restart. Retain the old keyring and combined keyring securely until all backups encrypted with old keys have expired or been re-encrypted. Never delete an old key merely because the live database has been rotated.

## Key loss and recovery

If the only copy of the keyring is lost, encrypted values and encrypted backups cannot be recovered. There is no password reset or database migration that can recreate the key. Restore the keyring from the separately protected recovery copy. If no copy exists, the affected encrypted data is permanently unreadable; do not silently reset the key and overwrite ciphertext.

## Encrypted backup and restore

Create a backup:

```bash
python vault.py backup --out /absolute/secure/path/neuronox-backup.nxb
```

Restore to a new path (the destination must not already exist):

```bash
python vault.py restore --from /absolute/secure/path/neuronox-backup.nxb \
  --to /absolute/secure/path/neuronox-restored.sqlite
```

Restore authenticates the encrypted backup and runs SQLite `integrity_check` before replacing the destination. Keep the matching keyring available. Perform periodic restore drills; a backup that has never been restored is not a proven recovery plan.

Account deletion removes rows from the live database, but cannot erase copies already present in encrypted backups. Define and enforce a backup-retention schedule separately.

## Authentication and email

- Email verification and password-reset tokens are random, single-use, expiring values; only token hashes are stored.
- Password reset revokes all active sessions.
- Login remains available to unverified users so an emergency response is not blocked.
- Health-data consent requires a verified email and a declared adult age group (18+). Under-18 and age-undeclared users cannot enable this consent.
- Default session limits are 24 hours absolute and 2 hours idle.
- MFA is **not implemented** in this step; it remains a future security enhancement.

Configure SMTP with `NEURONOX_SMTP_HOST`, `NEURONOX_SMTP_PORT`, `NEURONOX_SMTP_USER`, `NEURONOX_SMTP_PASSWORD`, `NEURONOX_SMTP_FROM`, and STARTTLS. Do not expose SMTP credentials in source code or logs. Actual delivery through your provider still needs an operational test.

For local development only, `NEURONOX_DEV_MAIL=1` writes email contents to an in-memory development outbox. The `/auth/dev-outbox` route is restricted to loopback requests. Never enable this mode in production.

## Logging and feedback

- New chat logs contain allow-listed metadata only; prompts, replies and clinician comments are not written to `logs.jsonl`.
- Existing legacy `logs.jsonl` is rewritten to allow-listed metadata on application startup. This does not guarantee forensic erasure from SSDs, filesystem snapshots or backups; protect and expire old backups.
- Feedback is tied to a reply record owned by the authenticated user. Feedback comments are encrypted and reads/deletes are owner-scoped.
- Browser feedback and health-data responses use authenticated routes; health-data responses are marked `Cache-Control: no-store`.

## Local-only configuration

`NEURONOX_COOKIE_SECURE=0` is only for local HTTP testing. Keep secure cookies enabled behind HTTPS in deployment. Configure `NEURONOX_ALLOWED_ORIGINS` narrowly; do not use wildcard origins with cookie authentication.

## Step 4.1 runtime verification notes

- When no `index.npy`/`chunks.json` knowledge index exists, the API can start for account and emergency-safety testing. Non-emergency chat fails closed with a clear knowledge-base-not-ready response; it does not send an ungrounded prompt to Ollama.
- If an index exists but `sentence-transformers` is unavailable, startup stops with an actionable dependency error.
- Application log redaction preserves Uvicorn access-formatter structure while replacing request paths, query strings and client addresses with constants. This avoids leaking reset/verification tokens in access logs and avoids formatter failures.
- For exact Windows PowerShell setup commands, see the matching section in `README.md`.

## Still required before production

- real SMTP delivery and bounce/abuse handling;
- browser testing on supported devices and HTTPS deployment;
- live Ollama/RAG pipeline tests and load/concurrency tests;
- independent penetration test and threat model;
- backup restore drill and key-recovery drill;
- privacy notice, consent text, retention and deletion review under applicable Indian law;
- clinician review of emergency handling, age gating and all medical content;
- MFA and stronger abuse controls (including IP-based rate limiting).
