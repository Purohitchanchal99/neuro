"""Field-level encryption and key management for Neuronox.

Key material is loaded from NEURONOX_KEYRING_FILE or NEURONOX_KEYRING (JSON).
Never store the keyring in SQLite or commit it to source control.
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import sys
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "nxenc1"


class VaultError(Exception):
    pass


def _b64e(value):
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64d(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def generate_keyring():
    kid = "k1"
    return {
        "active": kid,
        "keys": {kid: _b64e(secrets.token_bytes(32))},
        "index_key": _b64e(secrets.token_bytes(32)),
        "format": 1,
    }


def load_keyring():
    raw = os.getenv("NEURONOX_KEYRING")
    path = os.getenv("NEURONOX_KEYRING_FILE")
    if raw:
        try:
            ring = json.loads(raw)
        except Exception as exc:
            raise VaultError("Invalid NEURONOX_KEYRING JSON.") from exc
    elif path:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                ring = json.load(handle)
        except Exception as exc:
            raise VaultError("Cannot read NEURONOX_KEYRING_FILE.") from exc
    else:
        raise VaultError("Encryption keyring is not configured.")
    validate_keyring(ring)
    return ring


def validate_keyring(ring):
    if not isinstance(ring, dict) or ring.get("format") != 1:
        raise VaultError("Unsupported keyring format.")
    keys = ring.get("keys")
    if not isinstance(keys, dict) or ring.get("active") not in keys:
        raise VaultError("Keyring active key is missing.")
    try:
        for value in keys.values():
            if len(_b64d(value)) != 32:
                raise ValueError()
        if len(_b64d(ring["index_key"])) != 32:
            raise ValueError()
    except Exception as exc:
        raise VaultError("Keyring must contain valid 256-bit keys.") from exc
    return True


def encrypt(value, *, owner_id, table, row_id, field, keyring=None):
    ring = keyring or load_keyring()
    validate_keyring(ring)
    if not isinstance(value, str):
        raise VaultError("Only text values can be encrypted.")
    kid = ring["active"]
    nonce = secrets.token_bytes(12)
    aad = f"neuronox|{owner_id}|{table}|{row_id}|{field}".encode()
    cipher = AESGCM(_b64d(ring["keys"][kid])).encrypt(nonce, value.encode("utf-8"), aad)
    return ":".join((PREFIX, kid, _b64e(nonce), _b64e(cipher)))


def decrypt(token, *, owner_id, table, row_id, field, keyring=None):
    ring = keyring or load_keyring()
    validate_keyring(ring)
    if not isinstance(token, str) or not token.startswith(PREFIX + ":"):
        raise VaultError("Value is not encrypted.")
    try:
        prefix, kid, nonce_s, cipher_s = token.split(":", 3)
        key = ring["keys"][kid]
        aad = f"neuronox|{owner_id}|{table}|{row_id}|{field}".encode()
        plain = AESGCM(_b64d(key)).decrypt(_b64d(nonce_s), _b64d(cipher_s), aad)
        return plain.decode("utf-8")
    except Exception as exc:
        raise VaultError("Encrypted value cannot be authenticated or decrypted.") from exc


def blind_index(value, *, keyring=None):
    ring = keyring or load_keyring()
    validate_keyring(ring)
    return hmac.new(_b64d(ring["index_key"]), value.casefold().encode("utf-8"),
                    hashlib.sha256).hexdigest()


def migrate_plaintext(conn, keyring=None):
    """Back up, encrypt, verify and commit Step 3 plaintext data atomically; idempotent."""
    ring = keyring or load_keyring()
    validate_keyring(ring)
    counts = {"memories": 0, "memory_proposals": 0, "profiles": 0, "feedback": 0, "backup_path": None}
    # A persistent database gets an encrypted pre-migration backup before any data is changed.
    db_path = conn.execute("PRAGMA database_list").fetchone()[2]
    plaintext_exists = False
    for table in ("memories", "memory_proposals"):
        if conn.execute(f"SELECT 1 FROM {table} WHERE value NOT LIKE ? LIMIT 1",
                        (PREFIX + ":%",)).fetchone():
            plaintext_exists = True
    profile_cols = {r[1] for r in conn.execute("PRAGMA table_info(profiles)")}
    if "age_group" in profile_cols and conn.execute("SELECT 1 FROM profiles WHERE age_group IS NOT NULL LIMIT 1").fetchone():
        plaintext_exists = True
    if "display_name" in profile_cols and conn.execute("SELECT 1 FROM profiles WHERE display_name IS NOT NULL LIMIT 1").fetchone():
        plaintext_exists = True
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "feedback" in tables and conn.execute("SELECT 1 FROM feedback WHERE doctor_comment NOT LIKE ? LIMIT 1",
                                             (PREFIX + ":%",)).fetchone():
        plaintext_exists = True
    if db_path and plaintext_exists:
        backup_path = db_path + ".pre-step4-" + str(__import__("time").time_ns()) + ".nxb"
        encrypted_backup(conn, backup_path, ring)
        counts["backup_path"] = backup_path
    conn.execute("BEGIN IMMEDIATE")
    try:
        for table in ("memories", "memory_proposals"):
            rows = conn.execute(f"SELECT id,user_id,value,value_key FROM {table}").fetchall()
            for row in rows:
                if not str(row["value"]).startswith(PREFIX + ":"):
                    value = row["value"]
                    enc = encrypt(value, owner_id=row["user_id"], table=table,
                                  row_id=row["id"], field="value", keyring=ring)
                    idx = blind_index(row["value_key"], keyring=ring)
                    conn.execute(f"UPDATE {table} SET value=?, value_key=? WHERE id=? AND user_id=?",
                                 (enc, idx, row["id"], row["user_id"]))
                    counts[table] += 1
        if "feedback" in tables:
            rows = conn.execute("SELECT id,user_id,doctor_comment FROM feedback").fetchall()
            for row in rows:
                if not str(row["doctor_comment"]).startswith(PREFIX + ":"):
                    enc = encrypt(row["doctor_comment"], owner_id=row["user_id"], table="feedback",
                                  row_id=row["id"], field="doctor_comment", keyring=ring)
                    conn.execute("UPDATE feedback SET doctor_comment=? WHERE id=?", (enc, row["id"]))
                    counts["feedback"] += 1
        # age_group remains NULL in its legacy constrained column; encrypted copy is in age_group_enc.
        cols = {r[1] for r in conn.execute("PRAGMA table_info(profiles)")}
        if "age_group_enc" not in cols:
            conn.execute("ALTER TABLE profiles ADD COLUMN age_group_enc TEXT")
        if "display_name_enc" not in cols:
            conn.execute("ALTER TABLE profiles ADD COLUMN display_name_enc TEXT")
        rows = conn.execute("SELECT * FROM profiles").fetchall()
        for row in rows:
            if row["age_group"] is not None and not row["age_group_enc"]:
                enc = encrypt(row["age_group"], owner_id=row["user_id"], table="profiles",
                              row_id=row["user_id"], field="age_group", keyring=ring)
                conn.execute("UPDATE profiles SET age_group=NULL, age_group_enc=? WHERE user_id=?",
                             (enc, row["user_id"]))
                counts["profiles"] += 1
            if row["display_name"] is not None and not row["display_name_enc"]:
                enc = encrypt(row["display_name"], owner_id=row["user_id"], table="profiles",
                              row_id=row["user_id"], field="display_name", keyring=ring)
                conn.execute("UPDATE profiles SET display_name=NULL, display_name_enc=? WHERE user_id=?",
                             (enc, row["user_id"]))
                counts["profiles"] += 1
        # Verify every encrypted field before committing the migration.
        for table in ("memories", "memory_proposals"):
            rows = conn.execute(f"SELECT id,user_id,value FROM {table}").fetchall()
            for row in rows:
                if not str(row["value"]).startswith(PREFIX + ":"):
                    raise VaultError(f"Migration left plaintext in {table}.")
                decrypt(row["value"], owner_id=row["user_id"], table=table,
                        row_id=row["id"], field="value", keyring=ring)
        if "feedback" in tables:
            rows = conn.execute("SELECT id,user_id,doctor_comment FROM feedback").fetchall()
            for row in rows:
                if not str(row["doctor_comment"]).startswith(PREFIX + ":"):
                    raise VaultError("Migration left plaintext feedback.")
                decrypt(row["doctor_comment"], owner_id=row["user_id"], table="feedback",
                        row_id=row["id"], field="doctor_comment", keyring=ring)
        rows = conn.execute("SELECT * FROM profiles").fetchall()
        for row in rows:
            if row["age_group"] is not None or row["display_name"] is not None:
                raise VaultError("Migration left plaintext profile data.")
            if row["age_group_enc"]:
                decrypt(row["age_group_enc"], owner_id=row["user_id"], table="profiles",
                        row_id=row["user_id"], field="age_group", keyring=ring)
            if row["display_name_enc"]:
                decrypt(row["display_name_enc"], owner_id=row["user_id"], table="profiles",
                        row_id=row["user_id"], field="display_name", keyring=ring)
        conn.execute("INSERT OR IGNORE INTO schema_versions(version,applied_at) VALUES(4,?)",
                     (__import__("time").time(),))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return counts


def rotate_keyring(conn, old_ring, new_ring):
    """Re-encrypt every existing value with new_ring; caller must securely retain old ring until verified."""
    validate_keyring(old_ring)
    validate_keyring(new_ring)
    counts = {"memories": 0, "memory_proposals": 0, "profiles": 0, "feedback": 0, "backup_path": None}
    db_path = conn.execute("PRAGMA database_list").fetchone()[2]
    if db_path:
        backup_path = db_path + ".pre-rotation-" + str(__import__("time").time_ns()) + ".nxb"
        encrypted_backup(conn, backup_path, old_ring)
        counts["backup_path"] = backup_path
    conn.execute("BEGIN IMMEDIATE")
    try:
        for table in ("memories", "memory_proposals"):
            rows = conn.execute(f"SELECT id,user_id,value,value_key FROM {table}").fetchall()
            for row in rows:
                val = decrypt(row["value"], owner_id=row["user_id"], table=table,
                              row_id=row["id"], field="value", keyring=old_ring)
                enc = encrypt(val, owner_id=row["user_id"], table=table,
                              row_id=row["id"], field="value", keyring=new_ring)
                idx = blind_index(val, keyring=new_ring)
                conn.execute(f"UPDATE {table} SET value=?,value_key=? WHERE id=?",
                             (enc, idx, row["id"]))
                counts[table] += 1
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "feedback" in tables:
            rows = conn.execute("SELECT id,user_id,doctor_comment FROM feedback").fetchall()
            for row in rows:
                val = decrypt(row["doctor_comment"], owner_id=row["user_id"], table="feedback",
                              row_id=row["id"], field="doctor_comment", keyring=old_ring)
                enc = encrypt(val, owner_id=row["user_id"], table="feedback",
                              row_id=row["id"], field="doctor_comment", keyring=new_ring)
                conn.execute("UPDATE feedback SET doctor_comment=? WHERE id=?", (enc, row["id"]))
                counts["feedback"] += 1
        rows = conn.execute("SELECT * FROM profiles").fetchall()
        for row in rows:
            if row["age_group_enc"]:
                val = decrypt(row["age_group_enc"], owner_id=row["user_id"], table="profiles",
                              row_id=row["user_id"], field="age_group", keyring=old_ring)
                enc = encrypt(val, owner_id=row["user_id"], table="profiles",
                              row_id=row["user_id"], field="age_group", keyring=new_ring)
                conn.execute("UPDATE profiles SET age_group_enc=? WHERE user_id=?", (enc, row["user_id"]))
                counts["profiles"] += 1
            if row["display_name_enc"]:
                val = decrypt(row["display_name_enc"], owner_id=row["user_id"], table="profiles",
                              row_id=row["user_id"], field="display_name", keyring=old_ring)
                enc = encrypt(val, owner_id=row["user_id"], table="profiles",
                              row_id=row["user_id"], field="display_name", keyring=new_ring)
                conn.execute("UPDATE profiles SET display_name_enc=? WHERE user_id=?", (enc, row["user_id"]))
                counts["profiles"] += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return counts



def encrypted_backup(conn, destination, keyring=None):
    """Create an AES-GCM encrypted SQLite backup. The keyring is required to restore it."""
    import tempfile
    ring = keyring or load_keyring()
    validate_keyring(ring)
    fd, tmp = tempfile.mkstemp(prefix="neuronox-db-", suffix=".sqlite")
    os.close(fd)
    try:
        target = sqlite3.connect(tmp)
        try:
            conn.backup(target)
        finally:
            target.close()
        with open(tmp, "rb") as handle:
            plain = handle.read()
        kid = ring["active"]
        nonce = secrets.token_bytes(12)
        aad = f"neuronox-backup|v1|{kid}".encode()
        cipher = AESGCM(_b64d(ring["keys"][kid])).encrypt(nonce, plain, aad)
        payload = b"NXB1" + kid.encode("ascii") + b"\n" + nonce + cipher
        out = Path(destination)
        out.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(out), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        return str(out)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def restore_backup(source, destination, keyring=None, overwrite=False):
    """Restore only after AES-GCM authentication and SQLite integrity_check succeed."""
    import tempfile
    ring = keyring or load_keyring()
    validate_keyring(ring)
    target_path = Path(destination)
    if target_path.exists() and not overwrite:
        raise VaultError("Restore destination exists; pass overwrite=True after making a separate backup.")
    raw = Path(source).read_bytes()
    if not raw.startswith(b"NXB1") or len(raw) < 4 + 1 + 1 + 12 + 16:
        raise VaultError("Invalid encrypted backup format.")
    try:
        kid_b, rest = raw[4:].split(b"\n", 1)
        kid = kid_b.decode("ascii")
        nonce, cipher = rest[:12], rest[12:]
        aad = f"neuronox-backup|v1|{kid}".encode()
        plain = AESGCM(_b64d(ring["keys"][kid])).decrypt(nonce, cipher, aad)
    except Exception as exc:
        raise VaultError("Backup authentication failed or key is unavailable.") from exc
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=target_path.name + ".", dir=str(target_path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(plain)
            handle.flush()
            os.fsync(handle.fileno())
        check = sqlite3.connect(tmp)
        try:
            result = check.execute("PRAGMA integrity_check").fetchone()[0]
            if result != "ok":
                raise VaultError("Restored database failed SQLite integrity_check.")
        finally:
            check.close()
        os.chmod(tmp, 0o600)
        os.replace(tmp, target_path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return str(target_path)


def make_rotated_keyring(old_ring):
    validate_keyring(old_ring)
    new_ring = json.loads(json.dumps(old_ring))
    kid = "k" + secrets.token_hex(4)
    while kid in new_ring["keys"]:
        kid = "k" + secrets.token_hex(4)
    new_ring["keys"][kid] = _b64e(secrets.token_bytes(32))
    new_ring["active"] = kid
    new_ring["index_key"] = _b64e(secrets.token_bytes(32))
    return new_ring


def write_keyring(path):
    path = Path(path)
    if path.exists():
        raise VaultError("Refusing to overwrite an existing keyring.")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(generate_keyring(), indent=2) + "\n"
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(data)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return str(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Neuronox encryption key utility")
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate-keyring")
    gen.add_argument("--out", default="neuronox-keyring.json")
    sub.add_parser("check")
    sub.add_parser("migrate")
    backup = sub.add_parser("backup")
    backup.add_argument("--out", required=True)
    restore = sub.add_parser("restore")
    restore.add_argument("--from", dest="source", required=True)
    restore.add_argument("--to", dest="destination", required=True)
    restore.add_argument("--overwrite", action="store_true")
    rotate = sub.add_parser("rotate")
    rotate.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if args.command == "generate-keyring":
        print("Created:", write_keyring(args.out))
        print("Set NEURONOX_KEYRING_FILE to this path. Keep a secure offline backup.")
    elif args.command == "check":
        ring = load_keyring()
        print("Keyring valid. Active key:", ring["active"], "Available keys:", len(ring["keys"]))
    elif args.command == "migrate":
        import db
        ring = load_keyring()
        conn = db.connect()
        try:
            print(json.dumps(migrate_plaintext(conn, ring), indent=2))
        finally:
            conn.close()
    elif args.command == "backup":
        import db
        conn = db.connect()
        try:
            print(encrypted_backup(conn, args.out))
        finally:
            conn.close()
    elif args.command == "restore":
        print(restore_backup(args.source, args.destination, overwrite=args.overwrite))
    elif args.command == "rotate":
        import db
        old = load_keyring()
        new = make_rotated_keyring(old)
        # Persist the combined ring before touching the database so it can decrypt both old and new rows
        # if rotation is interrupted. Keep the old ring too until backup/restore checks are complete.
        fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(new, handle, indent=2)
            handle.write("\n")
        conn = db.connect()
        try:
            print(json.dumps(rotate_keyring(conn, old, new), indent=2))
            print("New combined keyring:", args.out)
        finally:
            conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
