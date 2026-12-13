"""Authentication core for Neuronox: standard library only, no web framework.

Passwords : hashlib.scrypt (a standard memory-hard password KDF), random 16-byte salt per user,
            parameters stored inside the hash string so they can be raised later.
Sessions  : random 256-bit token sent to the browser in an HttpOnly cookie; only its SHA-256
            hash is stored, so a leaked database does not leak usable tokens.
Access    : every user-owned lookup is scoped by user_id (see conversation helpers).
Nothing here logs or returns passwords, hashes or tokens (except login() returning the token
once, for the cookie).
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
import unicodedata
import uuid
from dataclasses import dataclass
from urllib.parse import urlsplit

import db


class AuthError(Exception):
    def __init__(self, code, reason=None):
        super().__init__(code)
        self.code = code
        self.reason = reason


@dataclass(frozen=True)
class AuthConfig:
    scrypt_n: int = 2 ** 15
    scrypt_r: int = 8
    scrypt_p: int = 1
    session_absolute_seconds: int = 24 * 3600      # hard limit, even if active
    session_idle_seconds: int = 2 * 3600           # expires if unused this long
    touch_interval_seconds: int = 60                # how often last_seen is refreshed
    max_failed_logins: int = 5
    lockout_window_seconds: int = 15 * 60
    min_password_length: int = 10
    max_password_length: int = 128
    cookie_name: str = "nx_session"
    cookie_secure: bool = True                      # set NEURONOX_COOKIE_SECURE=0 only for local http dev
    allowed_origins: tuple = ()

    @classmethod
    def from_env(cls):
        origins = tuple(o.strip() for o in os.getenv("NEURONOX_ALLOWED_ORIGINS", "").split(",") if o.strip())
        return cls(cookie_secure=os.getenv("NEURONOX_COOKIE_SECURE", "1") != "0", allowed_origins=origins)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_COMMON_PASSWORDS = {
    "password", "password1", "password123", "1234567890", "12345678910", "qwertyuiop", "qwerty12345",
    "iloveyou123", "welcome123", "admin12345", "letmein123", "abc1234567", "passw0rd123", "india12345",
    "neuronox123", "0123456789", "1q2w3e4r5t", "password@123", "changeme123",
}


def normalize_email(email):
    if not isinstance(email, str):
        raise AuthError("email_invalid")
    e = unicodedata.normalize("NFKC", email).strip().lower()
    if len(e) > 254 or not _EMAIL_RE.match(e) or any(ord(c) < 32 for c in e):
        raise AuthError("email_invalid")
    return e


def validate_password(password, email=""):
    if not isinstance(password, str):
        raise AuthError("password_weak", "Password must be text.")
    if len(password) < AuthConfig.min_password_length:
        raise AuthError("password_weak", f"Use at least {AuthConfig.min_password_length} characters.")
    if len(password) > AuthConfig.max_password_length:
        raise AuthError("password_weak", f"Use at most {AuthConfig.max_password_length} characters.")
    low = password.lower()
    if low in _COMMON_PASSWORDS:
        raise AuthError("password_weak", "This password is too common.")
    local = email.split("@")[0].lower() if email else ""
    if len(local) >= 4 and local in low:
        raise AuthError("password_weak", "Password must not contain your email name.")
    if len(set(password)) < 5:
        raise AuthError("password_weak", "Password is too repetitive.")


# ---------------------------------------------------------------------------
# Password hashing (scrypt from the standard library)
# ---------------------------------------------------------------------------
def _scrypt(password, salt, n, r, p, dklen=32):
    pw = unicodedata.normalize("NFKC", password).encode("utf-8")
    return hashlib.scrypt(pw, salt=salt, n=n, r=r, p=p, dklen=dklen, maxmem=128 * n * r * 2 + 2 ** 20)


def hash_password(password, cfg=AuthConfig()):
    salt = os.urandom(16)
    dk = _scrypt(password, salt, cfg.scrypt_n, cfg.scrypt_r, cfg.scrypt_p)
    b64 = lambda b: base64.b64encode(b).decode()
    return f"scrypt${cfg.scrypt_n}${cfg.scrypt_r}${cfg.scrypt_p}${b64(salt)}${b64(dk)}"


def _parse(stored):
    scheme, n, r, p, salt, h = stored.split("$")
    if scheme != "scrypt":
        raise ValueError("unknown scheme")
    return int(n), int(r), int(p), base64.b64decode(salt), base64.b64decode(h)


def verify_password(password, stored):
    try:
        n, r, p, salt, expected = _parse(stored)
        dk = _scrypt(password, salt, n, r, p, dklen=len(expected))
    except Exception:
        return False
    return hmac.compare_digest(dk, expected)


def needs_rehash(stored, cfg=AuthConfig()):
    try:
        n, r, p, _, _ = _parse(stored)
    except Exception:
        return True
    return (n, r, p) != (cfg.scrypt_n, cfg.scrypt_r, cfg.scrypt_p)


_DUMMY = {}


def _dummy_verify(password, cfg):
    """Spend the same time as a real check so unknown emails are not distinguishable by speed."""
    key = (cfg.scrypt_n, cfg.scrypt_r, cfg.scrypt_p)
    if key not in _DUMMY:
        _DUMMY[key] = hash_password("dummy-password-for-timing", cfg)
    verify_password(password if isinstance(password, str) else "", _DUMMY[key])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _now(now):
    return now if now is not None else time.time()


def _hash_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _attempt_key(email_n):
    return hashlib.sha256(b"nx-login:" + email_n.encode("utf-8")).hexdigest()


def public_user(row):
    """The only user shape that may leave the server. Never includes the hash."""
    keys = set(row.keys()) if hasattr(row, "keys") else set()
    return {"id": row["id"], "email": row["email"], "role": row["role"],
            "email_verified": bool(row["email_verified_at"]) if "email_verified_at" in keys else False}


# ---------------------------------------------------------------------------
# Registration and login
# ---------------------------------------------------------------------------
def register(conn, email, password, cfg=AuthConfig(), now=None):
    now = _now(now)
    email_n = normalize_email(email)
    validate_password(password, email_n)
    pw_hash = hash_password(password, cfg)          # hash first so duplicate emails cost the same time
    user_id = str(uuid.uuid4())
    try:
        with conn:
            conn.execute(
                "INSERT INTO users (id, email, password_hash, role, is_active, created_at) VALUES (?,?,?,?,1,?)",
                (user_id, email_n, pw_hash, "user", now),
            )
    except sqlite3.IntegrityError:
        db.audit(conn, "register_duplicate", None, "", now)
        raise AuthError("registration_failed")      # generic on purpose (limits email enumeration)
    db.audit(conn, "register", user_id, "", now)
    return user_id


def _is_locked(conn, key, cfg, now):
    n = conn.execute(
        "SELECT COUNT(*) FROM login_attempts WHERE key_hash=? AND success=0 AND attempted_at>?",
        (key, now - cfg.lockout_window_seconds),
    ).fetchone()[0]
    return n >= cfg.max_failed_logins


def _record_attempt(conn, key, success, cfg, now):
    with conn:
        conn.execute("DELETE FROM login_attempts WHERE attempted_at<=?", (now - cfg.lockout_window_seconds,))
        if success:
            conn.execute("DELETE FROM login_attempts WHERE key_hash=?", (key,))
        else:
            conn.execute("INSERT INTO login_attempts (key_hash, attempted_at, success) VALUES (?,?,0)", (key, now))


def login(conn, email, password, cfg=AuthConfig(), now=None):
    """Returns (token, public_user). The token is for the cookie only and must never be logged."""
    now = _now(now)
    try:
        email_n = normalize_email(email)
    except AuthError:
        _dummy_verify(password, cfg)
        raise AuthError("invalid_credentials")
    key = _attempt_key(email_n)
    if _is_locked(conn, key, cfg, now):
        db.audit(conn, "login_locked", None, "", now)
        raise AuthError("locked")
    row = conn.execute("SELECT * FROM users WHERE email=?", (email_n,)).fetchone()
    if row is None:
        _dummy_verify(password, cfg)
        ok = False
    else:
        ok = isinstance(password, str) and verify_password(password, row["password_hash"]) and bool(row["is_active"])
    if not ok:
        _record_attempt(conn, key, False, cfg, now)
        db.audit(conn, "login_failed", row["id"] if row else None, "", now)
        raise AuthError("invalid_credentials")
    _record_attempt(conn, key, True, cfg, now)
    if needs_rehash(row["password_hash"], cfg):
        with conn:
            conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(password, cfg), row["id"]))
    token = secrets.token_urlsafe(32)
    with conn:
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at, expires_at) VALUES (?,?,?,?,?)",
            (_hash_token(token), row["id"], now, now, now + cfg.session_absolute_seconds),
        )
    db.audit(conn, "login", row["id"], "", now)
    return token, public_user(row)


# ---------------------------------------------------------------------------
# Email verification and password reset (single-use, hashed tokens)
# ---------------------------------------------------------------------------
def issue_email_token(conn, user_id, purpose, ttl_seconds=3600, now=None):
    now = _now(now)
    if purpose not in ("verify_email", "password_reset"):
        raise AuthError("token_invalid")
    if conn.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone() is None:
        raise AuthError("not_found")
    recent = conn.execute("SELECT created_at FROM email_tokens WHERE user_id=? AND purpose=? "
                          "ORDER BY created_at DESC LIMIT 1", (user_id, purpose)).fetchone()
    if recent and now - recent["created_at"] < 60:
        raise AuthError("rate_limited")
    raw = secrets.token_urlsafe(32)
    with conn:
        conn.execute("DELETE FROM email_tokens WHERE user_id=? AND purpose=?", (user_id, purpose))
        conn.execute("INSERT INTO email_tokens(token_hash,user_id,purpose,created_at,expires_at) VALUES(?,?,?,?,?)",
                     (_hash_token(raw), user_id, purpose, now, now + ttl_seconds))
    return raw


def verify_email_token(conn, token, now=None):
    now = _now(now)
    if not isinstance(token, str) or len(token) > 200:
        raise AuthError("token_invalid")
    row = conn.execute("SELECT * FROM email_tokens WHERE token_hash=? AND purpose='verify_email'",
                       (_hash_token(token),)).fetchone()
    if row is None or row["consumed_at"] is not None or now >= row["expires_at"]:
        raise AuthError("token_invalid")
    with conn:
        changed = conn.execute("UPDATE email_tokens SET consumed_at=? WHERE token_hash=? AND consumed_at IS NULL "
                               "AND expires_at>?", (now, row["token_hash"], now)).rowcount
        if changed != 1:
            raise AuthError("token_invalid")
        conn.execute("UPDATE users SET email_verified_at=? WHERE id=?", (now, row["user_id"]))
    db.audit(conn, "email_verified", row["user_id"], "", now)
    return True


def request_password_reset(conn, email, ttl_seconds=1800, now=None):
    now = _now(now)
    try:
        email_n = normalize_email(email)
    except AuthError:
        return None
    row = conn.execute("SELECT id FROM users WHERE email=?", (email_n,)).fetchone()
    if row is None:
        return None
    try:
        return issue_email_token(conn, row["id"], "password_reset", ttl_seconds, now)
    except AuthError as exc:
        if exc.code == "rate_limited":
            return None
        raise


def reset_password(conn, token, new_password, cfg=AuthConfig(), now=None):
    now = _now(now)
    if not isinstance(token, str) or len(token) > 200:
        raise AuthError("token_invalid")
    row = conn.execute("SELECT * FROM email_tokens WHERE token_hash=? AND purpose='password_reset'",
                       (_hash_token(token),)).fetchone()
    if row is None or row["consumed_at"] is not None or now >= row["expires_at"]:
        raise AuthError("token_invalid")
    user = conn.execute("SELECT email FROM users WHERE id=?", (row["user_id"],)).fetchone()
    if user is None:
        raise AuthError("token_invalid")
    validate_password(new_password, user["email"])
    hashed = hash_password(new_password, cfg)
    with conn:
        changed = conn.execute("UPDATE email_tokens SET consumed_at=? WHERE token_hash=? AND consumed_at IS NULL "
                               "AND expires_at>?", (now, row["token_hash"], now)).rowcount
        if changed != 1:
            raise AuthError("token_invalid")
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hashed, row["user_id"]))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (row["user_id"],))
        conn.execute("DELETE FROM email_tokens WHERE user_id=? AND purpose='password_reset' AND token_hash<>?",
                     (row["user_id"], row["token_hash"]))
    db.audit(conn, "password_reset", row["user_id"], "", now)
    return True


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
def authenticate(conn, token, cfg=AuthConfig(), now=None):
    """Return the public user for a valid session token, else None."""
    now = _now(now)
    if not token or not isinstance(token, str) or len(token) > 200:
        return None
    th = _hash_token(token)
    row = conn.execute(
        "SELECT s.last_seen_at, s.expires_at, u.id, u.email, u.role, u.is_active, u.email_verified_at "
        "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash=?", (th,),
    ).fetchone()
    if row is None:
        return None
    if now >= row["expires_at"] or now - row["last_seen_at"] >= cfg.session_idle_seconds or not row["is_active"]:
        with conn:
            conn.execute("DELETE FROM sessions WHERE token_hash=?", (th,))
        return None
    if now - row["last_seen_at"] >= cfg.touch_interval_seconds:
        with conn:
            conn.execute("UPDATE sessions SET last_seen_at=? WHERE token_hash=?", (now, th))
    return public_user(row)


def logout(conn, token, now=None):
    now = _now(now)
    if not token or not isinstance(token, str):
        return False
    th = _hash_token(token)
    row = conn.execute("SELECT user_id FROM sessions WHERE token_hash=?", (th,)).fetchone()
    with conn:
        conn.execute("DELETE FROM sessions WHERE token_hash=?", (th,))
    if row:
        db.audit(conn, "logout", row["user_id"], "", now)
    return row is not None


def logout_all(conn, user_id, now=None):
    with conn:
        n = conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,)).rowcount
    db.audit(conn, "logout_all", user_id, f"sessions={n}", _now(now))
    return n


def purge_expired(conn, cfg=AuthConfig(), now=None):
    now = _now(now)
    with conn:
        n = conn.execute(
            "DELETE FROM sessions WHERE expires_at<=? OR last_seen_at<=?",
            (now, now - cfg.session_idle_seconds),
        ).rowcount
        conn.execute("DELETE FROM login_attempts WHERE attempted_at<=?", (now - cfg.lockout_window_seconds,))
    return n


def confirm_password(conn, user_id, password, cfg=AuthConfig(), now=None):
    """Re-check a logged-in user's password before a destructive action (counts toward lockout)."""
    now = _now(now)
    row = conn.execute("SELECT email, password_hash, is_active FROM users WHERE id=?", (user_id,)).fetchone()
    if row is None:
        _dummy_verify(password, cfg)
        raise AuthError("invalid_credentials")
    key = _attempt_key(row["email"])
    if _is_locked(conn, key, cfg, now):
        raise AuthError("locked")
    ok = isinstance(password, str) and verify_password(password, row["password_hash"]) and bool(row["is_active"])
    _record_attempt(conn, key, ok, cfg, now)
    if not ok:
        db.audit(conn, "password_confirm_failed", user_id, "", now)
        raise AuthError("invalid_credentials")
    return True


def delete_user(conn, user_id, now=None):
    """Delete an account and everything keyed to it (sessions, conversations, profile, consents, memory).
    Audit rows are kept but the user id is replaced by a one-way pseudonym; login-attempt rows are removed."""
    row = conn.execute("SELECT email FROM users WHERE id=?", (user_id,)).fetchone()
    if row is None:
        return False
    pseudo = "deleted:" + hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:12]
    with conn:
        conn.execute("UPDATE audit_log SET user_id=? WHERE user_id=?", (pseudo, user_id))
        conn.execute("DELETE FROM login_attempts WHERE key_hash=?", (_attempt_key(row["email"]),))
        conn.execute("DELETE FROM users WHERE id=?", (user_id,))
    db.audit(conn, "account_deleted", pseudo, "", _now(now))
    return True


# ---------------------------------------------------------------------------
# Per-user access control: every lookup is scoped by user_id.
# Not-owned and not-existing look identical (None / False) so ids cannot be probed.
# ---------------------------------------------------------------------------
def create_conversation(conn, user_id, now=None):
    now = _now(now)
    cid = str(uuid.uuid4())
    with conn:
        conn.execute("INSERT INTO conversations (id, user_id, created_at, last_active_at) VALUES (?,?,?,?)",
                     (cid, user_id, now, now))
    return cid


def get_conversation(conn, user_id, conversation_id):
    row = conn.execute("SELECT id, created_at, last_active_at FROM conversations WHERE id=? AND user_id=?",
                       (conversation_id, user_id)).fetchone()
    return dict(row) if row else None


def list_conversations(conn, user_id):
    rows = conn.execute("SELECT id, created_at, last_active_at FROM conversations WHERE user_id=? "
                        "ORDER BY last_active_at DESC", (user_id,)).fetchall()
    return [dict(r) for r in rows]


def touch_conversation(conn, user_id, conversation_id, now=None):
    with conn:
        n = conn.execute("UPDATE conversations SET last_active_at=? WHERE id=? AND user_id=?",
                         (_now(now), conversation_id, user_id)).rowcount
    return bool(n)


def delete_conversation(conn, user_id, conversation_id, now=None):
    with conn:
        n = conn.execute("DELETE FROM conversations WHERE id=? AND user_id=?", (conversation_id, user_id)).rowcount
    if n:
        db.audit(conn, "conversation_deleted", user_id, "", _now(now))
    return bool(n)


# ---------------------------------------------------------------------------
# Small pure helpers used by the web layer (so they can be tested without FastAPI)
# ---------------------------------------------------------------------------
def session_cookie_kwargs(cfg=AuthConfig()):
    return {"key": cfg.cookie_name, "httponly": True, "samesite": "lax", "secure": cfg.cookie_secure,
            "path": "/", "max_age": cfg.session_absolute_seconds}


def origin_allowed(origin, host, allowed_origins=()):
    """CSRF guard for state-changing requests. Requests with no Origin header (non-browser clients)
    pass; browsers always send Origin on cross-site POSTs."""
    if origin is None:
        return True
    if origin in allowed_origins:
        return True
    if origin == "null" or not host:
        return False
    try:
        return urlsplit(origin).netloc.lower() == host.lower()
    except ValueError:
        return False


def error_to_http(err):
    """Map an AuthError to (status_code, public_message)."""
    table = {
        "invalid_credentials": (401, "Invalid email or password."),
        "locked": (429, "Too many failed attempts. Please try again later."),
        "email_invalid": (400, "Please enter a valid email address."),
        "password_weak": (400, err.reason or "Password is not strong enough."),
        "registration_failed": (400, "Could not register with these details."),
        "rate_limited": (429, "Please wait before requesting another email."),
    }
    return table.get(err.code, (400, "Request failed."))
