"""SQLite storage for Neuronox (standard library only).

Every table that holds user data is keyed by user_id with ON DELETE CASCADE, so deleting an
account removes its sessions and conversations (and, from Step 3, its memory and consents).
"""
import os
import sqlite3
import time

DB_PATH = os.getenv("NEURONOX_DB", "neuronox.db")

# Memory categories. Everything except conversation_detail needs the "health_data" consent.
CATEGORIES = ("diet_preference", "allergy", "condition", "medication", "health_preference",
              "conversation_detail")
_CAT_SQL = ", ".join(f"'{c}'" for c in CATEGORIES)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,            -- stored normalised (trimmed, lower-case)
    password_hash TEXT NOT NULL,                   -- scrypt$n$r$p$salt$hash, never the password
    role          TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user','reviewer','admin')),
    is_active     INTEGER NOT NULL DEFAULT 1,
    email_verified_at REAL,
    created_at    REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS email_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose TEXT NOT NULL CHECK (purpose IN ('verify_email','password_reset')),
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    consumed_at REAL
);
CREATE INDEX IF NOT EXISTS idx_email_tokens_user ON email_tokens(user_id,purpose,expires_at);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash   TEXT PRIMARY KEY,                 -- SHA-256 of the token; the token itself is never stored
    user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at   REAL NOT NULL,
    last_seen_at REAL NOT NULL,
    expires_at   REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS login_attempts (
    key_hash     TEXT NOT NULL,                    -- SHA-256 of the normalised email (no plain email here)
    attempted_at REAL NOT NULL,
    success      INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_key ON login_attempts(key_hash, attempted_at);
CREATE TABLE IF NOT EXISTS conversations (
    id             TEXT PRIMARY KEY,
    user_id        TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at     REAL NOT NULL,
    last_active_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conv_user ON conversations(user_id);
CREATE TABLE IF NOT EXISTS profiles (              -- basic account profile (no health data)
    user_id      TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    display_name TEXT,
    display_name_enc TEXT,
    age_group    TEXT CHECK (age_group IS NULL OR age_group IN ('under_18','18_29','30_44','45_59','60_plus')),
    age_group_enc TEXT,
    updated_at   REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS consents (              -- current state, one row per purpose
    user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose    TEXT NOT NULL CHECK (purpose IN ('health_data','conversation_memory')),
    granted    INTEGER NOT NULL,
    version    TEXT NOT NULL,                      -- version of the consent text the user saw
    updated_at REAL NOT NULL,
    PRIMARY KEY (user_id, purpose)
);
CREATE TABLE IF NOT EXISTS consent_events (        -- history of every grant/revoke
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose TEXT NOT NULL,
    granted INTEGER NOT NULL,
    version TEXT NOT NULL,
    ts      REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (
    id                TEXT PRIMARY KEY,
    user_id           TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category          TEXT NOT NULL CHECK (category IN (__CATS__)),
    value             TEXT NOT NULL,
    value_key         TEXT NOT NULL,               -- normalised form, used to detect duplicates
    origin            TEXT NOT NULL DEFAULT 'user_reported' CHECK (origin IN ('user_reported','clinician_verified')),
    source            TEXT NOT NULL CHECK (source IN ('profile_form','chat_approved','edited')),
    confidence        TEXT NOT NULL DEFAULT 'certain' CHECK (confidence IN ('certain','unsure')),
    proposal_id       TEXT,
    created_at        REAL NOT NULL,
    updated_at        REAL NOT NULL,
    last_confirmed_at REAL NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_mem_unique ON memories(user_id, category, value_key);
CREATE INDEX IF NOT EXISTS idx_mem_user ON memories(user_id, category);
CREATE TABLE IF NOT EXISTS memory_proposals (      -- assistant suggestions; NOT facts until the user approves
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category    TEXT NOT NULL CHECK (category IN (__CATS__)),
    value       TEXT NOT NULL,
    value_key   TEXT NOT NULL,
    proposed_by TEXT NOT NULL DEFAULT 'assistant' CHECK (proposed_by = 'assistant'),
    status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
    created_at  REAL NOT NULL,
    decided_at  REAL,
    expires_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_prop_user ON memory_proposals(user_id, status);
CREATE TABLE IF NOT EXISTS reply_records (
    response_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reply_owner ON reply_records(user_id, conversation_id);
CREATE TABLE IF NOT EXISTS feedback (
    id TEXT PRIMARY KEY,
    response_id TEXT NOT NULL REFERENCES reply_records(response_id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    rating TEXT NOT NULL CHECK (rating IN ('good','bad')),
    doctor_comment TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    UNIQUE(response_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_feedback_owner ON feedback(user_id, created_at);
CREATE TABLE IF NOT EXISTS schema_versions (
    version INTEGER PRIMARY KEY,
    applied_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (             -- no FK on purpose: records survive account deletion
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      REAL NOT NULL,
    user_id TEXT,
    event   TEXT NOT NULL,
    detail  TEXT NOT NULL DEFAULT ''
);
"""


def connect(path=None):
    path = path or DB_PATH
    new_file = path != ":memory:" and not os.path.exists(path)
    conn = sqlite3.connect(path, check_same_thread=False)
    if new_file:
        try:
            os.chmod(path, 0o600)                   # database holds health-related data: owner-only
        except OSError:
            pass
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_db(conn)
    return conn


def init_db(conn):
    with conn:
        conn.executescript(SCHEMA.replace("__CATS__", _CAT_SQL))
        user_cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
        if "email_verified_at" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN email_verified_at REAL")
        profile_cols = {r[1] for r in conn.execute("PRAGMA table_info(profiles)")}
        if "age_group_enc" not in profile_cols:
            conn.execute("ALTER TABLE profiles ADD COLUMN age_group_enc TEXT")
        if "display_name_enc" not in profile_cols:
            conn.execute("ALTER TABLE profiles ADD COLUMN display_name_enc TEXT")


def audit(conn, event, user_id=None, detail="", now=None):
    """Append an audit record. Callers must never pass passwords, tokens or health text as detail."""
    with conn:
        conn.execute(
            "INSERT INTO audit_log (ts, user_id, event, detail) VALUES (?,?,?,?)",
            (now if now is not None else time.time(), user_id, event, str(detail)[:200]),
        )
