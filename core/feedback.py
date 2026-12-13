"""Owner-scoped reply records and feedback."""
import time
import uuid
import vault


class FeedbackError(Exception):
    pass


def record_reply(conn, user_id, conversation_id, response_id, now=None):
    now = time.time() if now is None else now
    owned = conn.execute("SELECT 1 FROM conversations WHERE id=? AND user_id=?",
                         (conversation_id, user_id)).fetchone()
    if not owned:
        raise FeedbackError("not_found")
    with conn:
        conn.execute("INSERT INTO reply_records(response_id,user_id,conversation_id,created_at) VALUES(?,?,?,?)",
                     (response_id, user_id, conversation_id, now))


def submit_feedback(conn, user_id, response_id, rating, doctor_comment="", now=None):
    now = time.time() if now is None else now
    if rating not in ("good", "bad"):
        raise FeedbackError("invalid_rating")
    if not isinstance(doctor_comment, str) or len(doctor_comment) > 1000:
        raise FeedbackError("invalid_comment")
    row = conn.execute("SELECT response_id FROM reply_records WHERE response_id=? AND user_id=?",
                       (response_id, user_id)).fetchone()
    if not row:
        raise FeedbackError("not_found")
    fid = str(uuid.uuid4())
    try:
        encrypted_comment = vault.encrypt(doctor_comment, owner_id=user_id, table="feedback",
                                          row_id=fid, field="doctor_comment")
    except vault.VaultError as exc:
        raise FeedbackError("storage_unavailable") from exc
    with conn:
        conn.execute("INSERT INTO feedback(id,response_id,user_id,rating,doctor_comment,created_at) "
                     "VALUES(?,?,?,?,?,?)", (fid, response_id, user_id, rating, encrypted_comment, now))
    return {"id": fid, "response_id": response_id, "rating": rating, "created_at": now}


def list_feedback(conn, user_id):
    rows = conn.execute("SELECT f.id,f.response_id,f.rating,f.doctor_comment,f.created_at "
                        "FROM feedback f WHERE f.user_id=? ORDER BY f.created_at DESC", (user_id,)).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["doctor_comment"] = vault.decrypt(item["doctor_comment"], owner_id=user_id,
                                                table="feedback", row_id=item["id"],
                                                field="doctor_comment")
        out.append(item)
    return out


def delete_feedback(conn, user_id, feedback_id):
    with conn:
        n = conn.execute("DELETE FROM feedback WHERE id=? AND user_id=?", (feedback_id, user_id)).rowcount
    return bool(n)
