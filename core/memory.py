"""Consent, profile and structured personal-health memory for Neuronox (standard library only).

Rules this module enforces:
  * Health information is stored only after explicit consent for the matching purpose.
  * Every row is scoped by user_id; not-owned and not-existing look identical (not_found).
  * Everything saved here is "user_reported". Nothing can be marked "clinician_verified" through
    this module or the API (that is reserved for a future reviewer workflow).
  * The assistant can only PROPOSE a memory. A proposal is not a fact and is never used until the
    user approves it.
  * Old items must be reconfirmed before they are treated as current (see usable_memories).
  * Revoking a consent deletes the stored items for that purpose.
  * Nothing here logs values; audit records carry only the category, never the text.
Sensitive values are encrypted at rest by vault.py. The keyring must be configured before health-data operations.
"""
import time
import unicodedata
import uuid

import auth
import db
import vault

DAY = 86400
CONSENT_VERSION = "2026-12-08"      # bump when a consent text changes: users must then consent again

PURPOSES = ("health_data", "conversation_memory")
CONSENT_TEXTS = {
    "health_data": (
        "Neuronox may store the health information you choose to give it (dietary preferences, allergies, "
        "health conditions, medicines, health preferences) so you do not have to repeat it. It is used only to "
        "personalise guidance. It is what you told us; it is never treated as a diagnosis or as clinically "
        "verified. You can view, edit, export or delete it at any time. Turning this off deletes the stored items."
    ),
    "conversation_memory": (
        "Neuronox may remember details from your conversations, but only items that you approve one by one. "
        "Nothing is remembered without your approval. You can view, edit, export or delete remembered items at "
        "any time. Turning this off deletes them."
    ),
}
CATEGORY_PURPOSE = {
    "diet_preference": "health_data", "allergy": "health_data", "condition": "health_data",
    "medication": "health_data", "health_preference": "health_data",
    "conversation_detail": "conversation_memory",
}
assert set(CATEGORY_PURPOSE) == set(db.CATEGORIES)

# After this many days an item is "needs_reconfirmation" and must not be used as current.
REVALIDATE_DAYS = {
    "diet_preference": 180, "allergy": 180, "condition": 180, "medication": 30,
    "health_preference": 180, "conversation_detail": 30,
}
AGE_GROUPS = ("under_18", "18_29", "30_44", "45_59", "60_plus")
CONFIDENCES = ("certain", "unsure")
MAX_VALUE_LEN = 200
MAX_MEMORIES = 200
MAX_PENDING_PROPOSALS = 20
PROPOSAL_TTL = 7 * DAY


class HealthDataError(Exception):
    def __init__(self, code, reason=None):
        super().__init__(code)
        self.code = code
        self.reason = reason


def _now(now):
    return now if now is not None else time.time()


def _encrypt(value, owner_id, table, row_id, field):
    try:
        return vault.encrypt(value, owner_id=owner_id, table=table, row_id=row_id, field=field)
    except vault.VaultError as exc:
        raise HealthDataError("encryption_unavailable") from exc


def _decrypt(value, owner_id, table, row_id, field):
    try:
        return vault.decrypt(value, owner_id=owner_id, table=table, row_id=row_id, field=field)
    except vault.VaultError as exc:
        raise HealthDataError("encrypted_data_unavailable") from exc


def _blind_index(value):
    try:
        return vault.blind_index(value)
    except vault.VaultError as exc:
        raise HealthDataError("encryption_unavailable") from exc


# ---------------------------------------------------------------------------
# Consent
# ---------------------------------------------------------------------------
def _check_purpose(purpose):
    if purpose not in PURPOSES:
        raise HealthDataError("invalid_purpose")


def has_consent(conn, user_id, purpose):
    """True only if consent is granted for the CURRENT consent text version."""
    row = conn.execute("SELECT granted, version FROM consents WHERE user_id=? AND purpose=?",
                       (user_id, purpose)).fetchone()
    return bool(row and row["granted"] and row["version"] == CONSENT_VERSION)


def _require_consent(conn, user_id, purpose):
    if not has_consent(conn, user_id, purpose):
        raise HealthDataError("consent_required", purpose)


def consent_state(conn, user_id):
    out = []
    for purpose in PURPOSES:
        row = conn.execute("SELECT granted, version, updated_at FROM consents WHERE user_id=? AND purpose=?",
                           (user_id, purpose)).fetchone()
        out.append({
            "purpose": purpose,
            "granted": has_consent(conn, user_id, purpose),
            "granted_version": row["version"] if row else None,
            "updated_at": row["updated_at"] if row else None,
            "current_version": CONSENT_VERSION,
            "text": CONSENT_TEXTS[purpose],
        })
    return out


def set_consent(conn, user_id, purpose, granted, version=None, now=None):
    """Grant (must quote the current text version) or revoke. Revoking deletes that purpose's data."""
    now = _now(now)
    _check_purpose(purpose)
    if granted is not True and granted is not False:
        raise HealthDataError("invalid_value", "granted must be true or false")
    if granted and version != CONSENT_VERSION:
        raise HealthDataError("invalid_version")
    if granted and purpose == "health_data":
        user = conn.execute("SELECT email_verified_at FROM users WHERE id=?", (user_id,)).fetchone()
        profile = get_profile(conn, user_id)
        if not user or user["email_verified_at"] is None:
            raise HealthDataError("email_verification_required")
        if profile["age_group"] not in ("18_29", "30_44", "45_59", "60_plus"):
            raise HealthDataError("adult_age_required")
    deleted = 0
    with conn:
        conn.execute(
            "INSERT INTO consents (user_id, purpose, granted, version, updated_at) VALUES (?,?,?,?,?) "
            "ON CONFLICT(user_id, purpose) DO UPDATE SET granted=excluded.granted, version=excluded.version, "
            "updated_at=excluded.updated_at",
            (user_id, purpose, int(granted), version if granted else CONSENT_VERSION, now))
        conn.execute("INSERT INTO consent_events (user_id, purpose, granted, version, ts) VALUES (?,?,?,?,?)",
                     (user_id, purpose, int(granted), version if granted else CONSENT_VERSION, now))
        if not granted:
            cats = [c for c, p in CATEGORY_PURPOSE.items() if p == purpose]
            marks = ",".join("?" * len(cats))
            deleted = conn.execute(f"DELETE FROM memories WHERE user_id=? AND category IN ({marks})",
                                   (user_id, *cats)).rowcount
            conn.execute(f"DELETE FROM memory_proposals WHERE user_id=? AND category IN ({marks})",
                         (user_id, *cats))
    db.audit(conn, "consent_granted" if granted else "consent_revoked", user_id,
             f"{purpose} deleted={deleted}", now)
    return {"purpose": purpose, "granted": bool(granted), "deleted": deleted}


# ---------------------------------------------------------------------------
# Basic profile (no health data, so no health consent)
# ---------------------------------------------------------------------------
def get_profile(conn, user_id):
    row = conn.execute("SELECT display_name, display_name_enc, age_group, age_group_enc, updated_at "
                       "FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    age = row["age_group"] if row else None
    name = row["display_name"] if row else None
    if row and row["age_group_enc"]:
        age = _decrypt(row["age_group_enc"], user_id, "profiles", user_id, "age_group")
    if row and row["display_name_enc"]:
        name = _decrypt(row["display_name_enc"], user_id, "profiles", user_id, "display_name")
    p = {"display_name": name,
         "age_group": age,
         "updated_at": row["updated_at"] if row else None}
    p["limited_mode"] = p["age_group"] == "under_18"       # the Dietitian MVP is 18+; limited mode later
    return p


def set_profile(conn, user_id, fields, now=None):
    """fields: any of display_name, age_group. A value of None clears that field."""
    now = _now(now)
    unknown = set(fields) - {"display_name", "age_group"}
    if unknown:
        raise HealthDataError("invalid_value", "unknown field")
    current = get_profile(conn, user_id)
    name, age = current["display_name"], current["age_group"]
    if "display_name" in fields:
        v = fields["display_name"]
        if v is None:
            name = None
        else:
            if not isinstance(v, str):
                raise HealthDataError("invalid_display_name")
            v = " ".join(unicodedata.normalize("NFKC", v).split())
            if not v or len(v) > 50 or any(ord(c) < 32 for c in v):
                raise HealthDataError("invalid_display_name")
            name = v
    if "age_group" in fields:
        v = fields["age_group"]
        if v is not None and v not in AGE_GROUPS:
            raise HealthDataError("invalid_age_group")
        age = v
    with conn:
        age_enc = _encrypt(age, user_id, "profiles", user_id, "age_group") if age is not None else None
        name_enc = _encrypt(name, user_id, "profiles", user_id, "display_name") if name is not None else None
        conn.execute("INSERT INTO profiles (user_id, display_name, display_name_enc, age_group, age_group_enc, updated_at) "
                     "VALUES (?,NULL,?,NULL,?,?) ON CONFLICT(user_id) DO UPDATE SET "
                     "display_name=NULL, display_name_enc=excluded.display_name_enc, age_group=NULL, "
                     "age_group_enc=excluded.age_group_enc, updated_at=excluded.updated_at",
                     (user_id, name_enc, age_enc, now))
    db.audit(conn, "profile_updated", user_id, ",".join(sorted(fields)), now)
    return get_profile(conn, user_id)


# ---------------------------------------------------------------------------
# Memories
# ---------------------------------------------------------------------------
def _purpose_for(category):
    if category not in CATEGORY_PURPOSE:
        raise HealthDataError("invalid_category")
    return CATEGORY_PURPOSE[category]


def _clean_value(value):
    if not isinstance(value, str):
        raise HealthDataError("invalid_value", "Value must be text.")
    v = " ".join(unicodedata.normalize("NFKC", value).split())     # also turns newlines/tabs into spaces
    if not v:
        raise HealthDataError("invalid_value", "Value cannot be empty.")
    if len(v) > MAX_VALUE_LEN:
        raise HealthDataError("invalid_value", f"Keep it under {MAX_VALUE_LEN} characters.")
    if any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise HealthDataError("invalid_value", "Value contains unsupported characters.")
    return v, v.casefold()


def _check_confidence(confidence):
    if confidence not in CONFIDENCES:
        raise HealthDataError("invalid_confidence")


def _public(row, now):
    age_days = (now - row["last_confirmed_at"]) / DAY
    limit = REVALIDATE_DAYS[row["category"]]
    stale = age_days > limit
    return {
        "id": row["id"], "category": row["category"], "value": _decrypt(row["value"], row["user_id"], "memories", row["id"], "value"),
        "origin": row["origin"], "clinically_verified": row["origin"] == "clinician_verified",
        "source": row["source"], "confidence": row["confidence"],
        "created_at": row["created_at"], "updated_at": row["updated_at"],
        "last_confirmed_at": row["last_confirmed_at"],
        "freshness": "needs_reconfirmation" if stale else "current",
        "reconfirm_after_days": limit,
    }


def get_memory(conn, user_id, memory_id, now=None):
    row = conn.execute("SELECT * FROM memories WHERE id=? AND user_id=?", (memory_id, user_id)).fetchone()
    return _public(row, _now(now)) if row else None


def add_memory(conn, user_id, category, value, confidence="certain", source="profile_form",
               now=None, proposal_id=None):
    """Returns (memory, created). Adding an item that already exists reconfirms it instead."""
    now = _now(now)
    _require_consent(conn, user_id, _purpose_for(category))
    _check_confidence(confidence)
    if source not in ("profile_form", "chat_approved"):
        raise HealthDataError("invalid_value", "bad source")
    value, key = _clean_value(value)
    key = _blind_index(key)
    existing = conn.execute("SELECT id FROM memories WHERE user_id=? AND category=? AND value_key=?",
                            (user_id, category, key)).fetchone()
    if existing:
        with conn:
            conn.execute("UPDATE memories SET last_confirmed_at=? WHERE id=?", (now, existing["id"]))
        db.audit(conn, "memory_reconfirmed", user_id, category, now)
        return get_memory(conn, user_id, existing["id"], now), False
    if conn.execute("SELECT COUNT(*) FROM memories WHERE user_id=?", (user_id,)).fetchone()[0] >= MAX_MEMORIES:
        raise HealthDataError("too_many")
    mid = str(uuid.uuid4())
    encrypted_value = _encrypt(value, user_id, "memories", mid, "value")
    with conn:
        conn.execute(
            "INSERT INTO memories (id, user_id, category, value, value_key, origin, source, confidence, "
            "proposal_id, created_at, updated_at, last_confirmed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (mid, user_id, category, encrypted_value, key, "user_reported", source, confidence, proposal_id, now, now, now))
    db.audit(conn, "memory_created", user_id, category, now)
    return get_memory(conn, user_id, mid, now), True


def _consented_categories(conn, user_id):
    return [c for c, p in CATEGORY_PURPOSE.items() if has_consent(conn, user_id, p)]


def list_memories(conn, user_id, category=None, now=None):
    """The user's saved items. Items whose consent is not currently valid are never returned."""
    now = _now(now)
    cats = _consented_categories(conn, user_id)
    if category is not None:
        _purpose_for(category)
        cats = [c for c in cats if c == category]
    if not cats:
        return []
    marks = ",".join("?" * len(cats))
    rows = conn.execute(f"SELECT * FROM memories WHERE user_id=? AND category IN ({marks}) "
                        "ORDER BY category, created_at", (user_id, *cats)).fetchall()
    return [_public(r, now) for r in rows]


def usable_memories(conn, user_id, now=None):
    """What a module may read. 'current' items may be used. 'needs_reconfirmation' items must be shown
    to the user and reconfirmed first; they must NOT be treated as current. Proposals are never included."""
    items = list_memories(conn, user_id, None, now)
    return {"current": [i for i in items if i["freshness"] == "current"],
            "needs_reconfirmation": [i for i in items if i["freshness"] != "current"]}


def update_memory(conn, user_id, memory_id, value=None, confidence=None, now=None):
    """Edit an item. An edit counts as the user confirming it, and drops any 'clinician_verified' status
    (the content changed, so the verification no longer applies)."""
    now = _now(now)
    row = conn.execute("SELECT * FROM memories WHERE id=? AND user_id=?", (memory_id, user_id)).fetchone()
    if row is None:
        raise HealthDataError("not_found")
    _require_consent(conn, user_id, CATEGORY_PURPOSE[row["category"]])
    new_value = _decrypt(row["value"], user_id, "memories", memory_id, "value")
    new_key = row["value_key"]
    if value is not None:
        new_value, plain_key = _clean_value(value)
        new_key = _blind_index(plain_key)
        clash = conn.execute("SELECT id FROM memories WHERE user_id=? AND category=? AND value_key=? AND id<>?",
                             (user_id, row["category"], new_key, memory_id)).fetchone()
        if clash:
            raise HealthDataError("duplicate")
    new_conf = row["confidence"]
    if confidence is not None:
        _check_confidence(confidence)
        new_conf = confidence
    encrypted_value = _encrypt(new_value, user_id, "memories", memory_id, "value")
    with conn:
        conn.execute("UPDATE memories SET value=?, value_key=?, confidence=?, origin='user_reported', "
                     "source='edited', updated_at=?, last_confirmed_at=? WHERE id=? AND user_id=?",
                     (encrypted_value, new_key, new_conf, now, now, memory_id, user_id))
    db.audit(conn, "memory_updated", user_id, row["category"], now)
    return get_memory(conn, user_id, memory_id, now)


def reconfirm_memory(conn, user_id, memory_id, now=None):
    now = _now(now)
    row = conn.execute("SELECT category FROM memories WHERE id=? AND user_id=?", (memory_id, user_id)).fetchone()
    if row is None:
        raise HealthDataError("not_found")
    _require_consent(conn, user_id, CATEGORY_PURPOSE[row["category"]])
    with conn:
        conn.execute("UPDATE memories SET last_confirmed_at=? WHERE id=? AND user_id=?", (now, memory_id, user_id))
    db.audit(conn, "memory_reconfirmed", user_id, row["category"], now)
    return get_memory(conn, user_id, memory_id, now)


def delete_memory(conn, user_id, memory_id, now=None):
    row = conn.execute("SELECT category FROM memories WHERE id=? AND user_id=?", (memory_id, user_id)).fetchone()
    if row is None:
        raise HealthDataError("not_found")
    with conn:
        conn.execute("DELETE FROM memories WHERE id=? AND user_id=?", (memory_id, user_id))
    db.audit(conn, "memory_deleted", user_id, row["category"], _now(now))
    return True


# ---------------------------------------------------------------------------
# Proposals: the assistant may SUGGEST; only the user's approval creates a memory.
# ---------------------------------------------------------------------------
def _public_proposal(row):
    return {"id": row["id"], "category": row["category"], "value": _decrypt(row["value"], row["user_id"], "memory_proposals", row["id"], "value"), "proposed_by": row["proposed_by"],
            "status": row["status"], "created_at": row["created_at"], "expires_at": row["expires_at"]}


def propose_memory(conn, user_id, category, value, now=None, ttl_seconds=PROPOSAL_TTL):
    """Internal API for the assistant. Without consent nothing is stored (the assistant should ask the
    user to opt in instead). A proposal is NOT a memory and is never returned by usable_memories."""
    now = _now(now)
    _require_consent(conn, user_id, _purpose_for(category))
    value, key = _clean_value(value)
    key = _blind_index(key)
    if conn.execute("SELECT 1 FROM memories WHERE user_id=? AND category=? AND value_key=?",
                    (user_id, category, key)).fetchone():
        raise HealthDataError("duplicate")
    pending = conn.execute("SELECT * FROM memory_proposals WHERE user_id=? AND category=? AND value_key=? "
                           "AND status='pending' AND expires_at>?", (user_id, category, key, now)).fetchone()
    if pending:
        return _public_proposal(pending)
    if conn.execute("SELECT COUNT(*) FROM memory_proposals WHERE user_id=? AND status='pending' AND expires_at>?",
                    (user_id, now)).fetchone()[0] >= MAX_PENDING_PROPOSALS:
        raise HealthDataError("too_many")
    pid = str(uuid.uuid4())
    encrypted_value = _encrypt(value, user_id, "memory_proposals", pid, "value")
    with conn:
        conn.execute("INSERT INTO memory_proposals (id, user_id, category, value, value_key, proposed_by, status, "
                     "created_at, expires_at) VALUES (?,?,?,?,?,'assistant','pending',?,?)",
                     (pid, user_id, category, encrypted_value, key, now, now + ttl_seconds))
    db.audit(conn, "memory_proposed", user_id, category, now)
    return _public_proposal(conn.execute("SELECT * FROM memory_proposals WHERE id=?", (pid,)).fetchone())


def list_proposals(conn, user_id, now=None):
    now = _now(now)
    cats = _consented_categories(conn, user_id)
    if not cats:
        return []
    marks = ",".join("?" * len(cats))
    rows = conn.execute(f"SELECT * FROM memory_proposals WHERE user_id=? AND status='pending' AND expires_at>? "
                        f"AND category IN ({marks}) ORDER BY created_at", (user_id, now, *cats)).fetchall()
    return [_public_proposal(r) for r in rows]


def _pending_proposal(conn, user_id, proposal_id):
    row = conn.execute("SELECT * FROM memory_proposals WHERE id=? AND user_id=? AND status='pending'",
                       (proposal_id, user_id)).fetchone()
    if row is None:
        raise HealthDataError("not_found")
    return row


def approve_proposal(conn, user_id, proposal_id, confidence="certain", now=None):
    now = _now(now)
    row = _pending_proposal(conn, user_id, proposal_id)
    if now >= row["expires_at"]:
        raise HealthDataError("expired")
    _require_consent(conn, user_id, CATEGORY_PURPOSE[row["category"]])
    proposal_value = _decrypt(row["value"], user_id, "memory_proposals", proposal_id, "value")
    memory, _ = add_memory(conn, user_id, row["category"], proposal_value, confidence,
                           "chat_approved", now, proposal_id=proposal_id)
    with conn:
        conn.execute("UPDATE memory_proposals SET status='approved', decided_at=? WHERE id=? AND user_id=?",
                     (now, proposal_id, user_id))
    db.audit(conn, "proposal_approved", user_id, row["category"], now)
    return memory


def reject_proposal(conn, user_id, proposal_id, now=None):
    now = _now(now)
    row = _pending_proposal(conn, user_id, proposal_id)
    with conn:
        conn.execute("UPDATE memory_proposals SET status='rejected', decided_at=? WHERE id=? AND user_id=?",
                     (now, proposal_id, user_id))
    db.audit(conn, "proposal_rejected", user_id, row["category"], now)
    return True


# ---------------------------------------------------------------------------
# Export and account deletion
# ---------------------------------------------------------------------------
def export_user_data(conn, user_id, now=None):
    """Everything stored about this user, JSON-serialisable. Never includes password hashes or tokens."""
    now = _now(now)
    user = conn.execute("SELECT id, email, role, created_at FROM users WHERE id=?", (user_id,)).fetchone()
    if user is None:
        raise HealthDataError("not_found")
    q = lambda sql, *a: [dict(r) for r in conn.execute(sql, a).fetchall()]
    db.audit(conn, "data_exported", user_id, "", now)
    return {
        "format_version": 1,
        "exported_at": now,
        "account": dict(user),
        "profile": get_profile(conn, user_id),
        "consents": q("SELECT purpose, granted, version, updated_at FROM consents WHERE user_id=?", user_id),
        "consent_history": q("SELECT purpose, granted, version, ts FROM consent_events WHERE user_id=? ORDER BY ts, id",
                             user_id),
        "memories": [_public(r, now) for r in conn.execute(
            "SELECT * FROM memories WHERE user_id=? ORDER BY category, created_at", (user_id,)).fetchall()],
        "memory_proposals": [
            {"id": r["id"], "category": r["category"],
             "value": _decrypt(r["value"], user_id, "memory_proposals", r["id"], "value"),
             "proposed_by": r["proposed_by"], "status": r["status"], "created_at": r["created_at"],
             "decided_at": r["decided_at"], "expires_at": r["expires_at"]}
            for r in conn.execute("SELECT * FROM memory_proposals WHERE user_id=? ORDER BY created_at",
                                  (user_id,)).fetchall()],
        "feedback": [
            {"id": r["id"], "response_id": r["response_id"], "rating": r["rating"],
             "doctor_comment": _decrypt(r["doctor_comment"], user_id, "feedback", r["id"], "doctor_comment"),
             "created_at": r["created_at"]}
            for r in conn.execute("SELECT * FROM feedback WHERE user_id=? ORDER BY created_at",
                                  (user_id,)).fetchall()],
        "conversations": q("SELECT id, created_at, last_active_at FROM conversations WHERE user_id=?", user_id),
        "activity": q("SELECT ts, event FROM audit_log WHERE user_id=? ORDER BY id", user_id),
        "notes": "Conversation text is not stored on the server yet; only conversation ids and times.",
    }


def delete_account(conn, user_id, password, cfg=auth.AuthConfig(), now=None):
    """Permanently delete the account and everything linked to it. Requires the current password."""
    try:
        auth.confirm_password(conn, user_id, password, cfg, now)
    except auth.AuthError as e:
        raise HealthDataError("locked" if e.code == "locked" else "bad_password")
    return auth.delete_user(conn, user_id, now)


def error_to_http(err):
    table = {
        "consent_required": (403, f"Consent needed first ({err.reason}). Turn it on in My Health Data."),
        "invalid_purpose": (404, "Unknown consent."),
        "invalid_version": (400, "The consent text has changed. Please read and accept the current version."),
        "invalid_category": (400, "Unknown category."),
        "invalid_value": (400, err.reason or "Invalid value."),
        "invalid_confidence": (400, "Confidence must be 'certain' or 'unsure'."),
        "invalid_age_group": (400, "Unknown age group."),
        "invalid_display_name": (400, "Display name must be 1-50 characters."),
        "not_found": (404, "Not found."),
        "expired": (410, "This suggestion has expired."),
        "duplicate": (409, "This item already exists."),
        "too_many": (400, "Too many items. Please delete some first."),
        "bad_password": (403, "Password is incorrect."),
        "locked": (429, "Too many failed attempts. Please try again later."),
        "confirm_required": (400, "Please confirm the deletion."),
        "encryption_unavailable": (503, "Secure storage is not configured. Contact support."),
        "encrypted_data_unavailable": (503, "Stored data cannot be securely decrypted. Contact support."),
        "email_verification_required": (403, "Verify your email before enabling health-data storage."),
        "adult_age_required": (403, "Declare an adult age group before enabling health-data storage."),
    }
    return table.get(err.code, (400, "Request failed."))
