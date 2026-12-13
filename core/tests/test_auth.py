"""Tests for registration, login, logout, sessions and per-user access control.

LOCALLY TESTED (real code, in-memory SQLite): auth.py and db.py.
STATIC CHECKS ONLY (source inspection, not runtime): api_auth.py and the app.py wiring,
because FastAPI could not be installed in the build environment.
"""
import ast
import hashlib
import logging
import os
import unittest
from unittest import mock

import auth
import db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAST = auth.AuthConfig(scrypt_n=2 ** 4)            # cheap hashing so tests run fast
PW = "correct horse battery 42"
PW2 = "another long passphrase 77"


def dump_db(conn):
    out = []
    for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        for row in conn.execute(f"SELECT * FROM {name}").fetchall():
            out.append(f"{name}: " + " | ".join(str(v) for v in tuple(row)))
    return "\n".join(out)


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


class Base(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")

    def tearDown(self):
        self.conn.close()

    def reg(self, email="alice@example.com", pw=PW, now=1000.0, cfg=FAST):
        return auth.register(self.conn, email, pw, cfg, now)

    def login(self, email="alice@example.com", pw=PW, now=1000.0, cfg=FAST):
        return auth.login(self.conn, email, pw, cfg, now)

    def code(self, fn, *a, **k):
        with self.assertRaises(auth.AuthError) as cm:
            fn(*a, **k)
        return cm.exception.code


class TestRegistration(Base):
    def test_register_success_and_email_normalized(self):
        uid = self.reg(" Alice@Example.COM ")
        row = self.conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        self.assertEqual(row["email"], "alice@example.com")
        self.assertEqual(row["role"], "user")

    def test_duplicate_email_rejected_case_insensitive_and_generic(self):
        self.reg("alice@example.com")
        self.assertEqual(self.code(self.reg, "ALICE@example.com", PW2), "registration_failed")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)

    def test_invalid_emails_rejected(self):
        for bad in ["", "abc", "a@b", "a b@c.com", None, 123, "x" * 250 + "@a.com", "a@@b.com", "a\x00@b.com"]:
            with self.subTest(email=bad):
                self.assertEqual(self.code(auth.register, self.conn, bad, PW, FAST), "email_invalid")

    def test_weak_passwords_rejected(self):
        cases = ["short1", "password123", "aaaaaaaaaaaa", "x" * 129, "alice-secret-1", None, 12345678901234]
        for bad in cases:
            with self.subTest(pw=bad):
                self.assertEqual(self.code(auth.register, self.conn, "alice@example.com", bad, FAST),
                                 "password_weak")

    def test_plain_text_password_never_stored(self):
        self.reg(pw=PW)
        self.assertNotIn(PW, dump_db(self.conn))

    def test_hash_format_and_unique_salts(self):
        self.reg("a1@example.com", PW)
        self.reg("b1@example.com", PW)
        hashes = [r[0] for r in self.conn.execute("SELECT password_hash FROM users").fetchall()]
        self.assertTrue(all(h.startswith("scrypt$") for h in hashes))
        self.assertNotEqual(hashes[0], hashes[1])      # same password, different salt

    def test_default_scrypt_parameters(self):
        self.assertTrue(auth.hash_password(PW).startswith("scrypt$32768$8$1$"))

    def test_verify_password(self):
        h = auth.hash_password(PW, FAST)
        self.assertTrue(auth.verify_password(PW, h))
        self.assertFalse(auth.verify_password(PW2, h))
        for garbage in ["", "garbage", "scrypt$1$2", "bcrypt$16$8$1$aa$bb", "scrypt$x$y$z$a$b"]:
            self.assertFalse(auth.verify_password(PW, garbage))

    def test_unicode_password(self):
        h = auth.hash_password("pässwörd-ñ-12345", FAST)
        self.assertTrue(auth.verify_password("pässwörd-ñ-12345", h))

    def test_needs_rehash_and_upgrade_on_login(self):
        self.reg()
        h = self.conn.execute("SELECT password_hash FROM users").fetchone()[0]
        stronger = auth.AuthConfig(scrypt_n=2 ** 5)
        self.assertFalse(auth.needs_rehash(h, FAST))
        self.assertTrue(auth.needs_rehash(h, stronger))
        self.login(cfg=stronger)
        h2 = self.conn.execute("SELECT password_hash FROM users").fetchone()[0]
        self.assertTrue(h2.startswith("scrypt$32$"))
        self.assertTrue(auth.verify_password(PW, h2))


class TestLogin(Base):
    def setUp(self):
        super().setUp()
        self.uid = self.reg()

    def test_login_success(self):
        token, user = self.login()
        self.assertGreaterEqual(len(token), 40)
        self.assertEqual(user, {"id": self.uid, "email": "alice@example.com", "role": "user", "email_verified": False})
        self.assertNotIn("password_hash", user)

    def test_token_never_stored_in_plain_text(self):
        token, _ = self.login()
        self.assertNotIn(token, dump_db(self.conn))
        stored = self.conn.execute("SELECT token_hash FROM sessions").fetchone()[0]
        self.assertEqual(stored, hashlib.sha256(token.encode()).hexdigest())

    def test_wrong_password_and_unknown_email_are_indistinguishable(self):
        c1 = self.code(self.login, "alice@example.com", PW2)
        c2 = self.code(self.login, "nobody@example.com", PW)
        self.assertEqual(c1, "invalid_credentials")
        self.assertEqual(c2, "invalid_credentials")
        e1 = auth.error_to_http(auth.AuthError(c1))
        e2 = auth.error_to_http(auth.AuthError(c2))
        self.assertEqual(e1, e2)
        self.assertEqual(e1[0], 401)

    def test_email_case_and_whitespace_insensitive(self):
        token, user = self.login("  ALICE@Example.com ")
        self.assertEqual(user["id"], self.uid)

    def test_malformed_input_is_invalid_credentials(self):
        for email, pw in [("not-an-email", PW), (None, PW), ("alice@example.com", None), ("alice@example.com", ""),
                          ("alice@example.com", 12345)]:
            with self.subTest(email=email, pw=pw):
                self.assertEqual(self.code(self.login, email, pw), "invalid_credentials")

    def test_sql_injection_attempts_fail(self):
        for email, pw in [("' OR '1'='1' --", PW), ("alice@example.com' OR '1'='1", PW),
                          ("alice@example.com", "' OR 1=1 --"), ("alice@example.com", "x'; DROP TABLE users;--")]:
            with self.subTest(email=email, pw=pw):
                self.assertEqual(self.code(self.login, email, pw), "invalid_credentials")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)

    def test_lockout_after_repeated_failures(self):
        for i in range(5):
            self.assertEqual(self.code(self.login, "alice@example.com", PW2, 2000.0 + i), "invalid_credentials")
        self.assertEqual(self.code(self.login, "alice@example.com", PW, 2010.0), "locked")   # even correct pw
        self.assertEqual(auth.error_to_http(auth.AuthError("locked"))[0], 429)

    def test_lockout_expires(self):
        for i in range(5):
            self.code(self.login, "alice@example.com", PW2, 2000.0 + i)
        self.assertEqual(self.code(self.login, "alice@example.com", PW, 2100.0), "locked")
        token, _ = self.login("alice@example.com", PW, 2000.0 + 4 + 15 * 60 + 1)
        self.assertTrue(token)

    def test_lockout_applies_to_unknown_emails_too(self):
        for i in range(5):
            self.code(self.login, "ghost@example.com", PW, 3000.0 + i)
        self.assertEqual(self.code(self.login, "ghost@example.com", PW, 3010.0), "locked")

    def test_success_resets_failure_counter(self):
        for i in range(4):
            self.code(self.login, "alice@example.com", PW2, 2000.0 + i)
        self.login("alice@example.com", PW, 2010.0)
        for i in range(4):
            self.code(self.login, "alice@example.com", PW2, 2020.0 + i)
        self.assertTrue(self.login("alice@example.com", PW, 2030.0)[0])      # not locked

    def test_login_attempts_table_has_no_plain_email(self):
        self.code(self.login, "alice@example.com", PW2)
        rows = self.conn.execute("SELECT * FROM login_attempts").fetchall()
        self.assertEqual(len(rows), 1)
        self.assertNotIn("alice", " ".join(str(v) for v in tuple(rows[0])))

    def test_inactive_user_cannot_login(self):
        with self.conn:
            self.conn.execute("UPDATE users SET is_active=0")
        self.assertEqual(self.code(self.login), "invalid_credentials")

    def test_dummy_hash_used_for_unknown_email(self):
        with mock.patch.object(auth, "_dummy_verify") as dv:
            self.code(self.login, "ghost@example.com", PW)
            dv.assert_called_once()


class TestSessions(Base):
    def setUp(self):
        super().setUp()
        self.uid = self.reg()
        self.cfg = auth.AuthConfig(scrypt_n=2 ** 4, session_absolute_seconds=1000,
                                   session_idle_seconds=500, touch_interval_seconds=10)

    def session_count(self):
        return self.conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]

    def test_authenticate_valid_and_invalid_tokens(self):
        token, _ = self.login()
        self.assertEqual(auth.authenticate(self.conn, token, FAST, 1001.0)["id"], self.uid)
        for bad in [None, "", "garbage", "x" * 500, "' OR '1'='1", 12345, token + "x", token[:-1]]:
            with self.subTest(token=bad):
                self.assertIsNone(auth.authenticate(self.conn, bad, FAST, 1001.0))

    def test_absolute_expiry_even_when_active(self):
        token, _ = auth.login(self.conn, "alice@example.com", PW, self.cfg, 0.0)
        self.assertIsNotNone(auth.authenticate(self.conn, token, self.cfg, 400.0))
        self.assertIsNotNone(auth.authenticate(self.conn, token, self.cfg, 800.0))
        self.assertIsNone(auth.authenticate(self.conn, token, self.cfg, 1000.0))
        self.assertEqual(self.session_count(), 0)

    def test_idle_expiry(self):
        token, _ = auth.login(self.conn, "alice@example.com", PW, self.cfg, 0.0)
        self.assertIsNone(auth.authenticate(self.conn, token, self.cfg, 501.0))
        self.assertEqual(self.session_count(), 0)

    def test_activity_extends_idle_window(self):
        token, _ = auth.login(self.conn, "alice@example.com", PW, self.cfg, 0.0)
        auth.authenticate(self.conn, token, self.cfg, 400.0)
        self.assertIsNotNone(auth.authenticate(self.conn, token, self.cfg, 800.0))   # 400s since last use < 500

    def test_last_seen_not_written_on_every_request(self):
        token, _ = auth.login(self.conn, "alice@example.com", PW, self.cfg, 0.0)
        auth.authenticate(self.conn, token, self.cfg, 5.0)
        self.assertEqual(self.conn.execute("SELECT last_seen_at FROM sessions").fetchone()[0], 0.0)
        auth.authenticate(self.conn, token, self.cfg, 20.0)
        self.assertEqual(self.conn.execute("SELECT last_seen_at FROM sessions").fetchone()[0], 20.0)

    def test_logout_invalidates_session(self):
        token, _ = self.login()
        self.assertTrue(auth.logout(self.conn, token, 1001.0))
        self.assertIsNone(auth.authenticate(self.conn, token, FAST, 1002.0))
        self.assertFalse(auth.logout(self.conn, token, 1003.0))     # second logout is harmless
        for bad in [None, "", "garbage", 5]:
            self.assertFalse(auth.logout(self.conn, bad))

    def test_each_login_gets_a_new_token(self):
        t1, _ = self.login(now=1000.0)
        t2, _ = self.login(now=1001.0)
        self.assertNotEqual(t1, t2)
        self.assertIsNotNone(auth.authenticate(self.conn, t1, FAST, 1002.0))   # other devices stay logged in
        self.assertIsNotNone(auth.authenticate(self.conn, t2, FAST, 1002.0))

    def test_logout_all_only_affects_that_user(self):
        bob = self.reg("bob@example.com", PW2)
        a1, _ = self.login(now=1000.0)
        a2, _ = self.login(now=1001.0)
        b1, _ = self.login("bob@example.com", PW2, 1002.0)
        self.assertEqual(auth.logout_all(self.conn, self.uid, 1003.0), 2)
        self.assertIsNone(auth.authenticate(self.conn, a1, FAST, 1004.0))
        self.assertIsNone(auth.authenticate(self.conn, a2, FAST, 1004.0))
        self.assertEqual(auth.authenticate(self.conn, b1, FAST, 1004.0)["id"], bob)

    def test_purge_expired(self):
        auth.login(self.conn, "alice@example.com", PW, self.cfg, 0.0)
        live, _ = auth.login(self.conn, "alice@example.com", PW, self.cfg, 900.0)
        self.assertEqual(auth.purge_expired(self.conn, self.cfg, 1000.0), 1)
        self.assertIsNotNone(auth.authenticate(self.conn, live, self.cfg, 1001.0))

    def test_deactivated_user_loses_existing_session(self):
        token, _ = self.login()
        with self.conn:
            self.conn.execute("UPDATE users SET is_active=0")
        self.assertIsNone(auth.authenticate(self.conn, token, FAST, 1001.0))


class TestSecretsNeverLeak(Base):
    def test_audit_log_and_logging_contain_no_secrets(self):
        records = []

        class Capture(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        root = logging.getLogger()
        handler, old_level = Capture(), root.level
        root.addHandler(handler)
        root.setLevel(logging.DEBUG)
        try:
            self.reg()
            self.code(self.login, "alice@example.com", PW2)
            token, _ = self.login()
            auth.authenticate(self.conn, token, FAST, 1001.0)
            auth.logout(self.conn, token, 1002.0)
        finally:
            root.removeHandler(handler)
            root.setLevel(old_level)
        audit = " ".join(str(tuple(r)) for r in self.conn.execute("SELECT * FROM audit_log").fetchall())
        for secret in (PW, PW2, token):
            self.assertNotIn(secret, audit)
            self.assertNotIn(secret, " ".join(records))
        events = {r["event"] for r in self.conn.execute("SELECT event FROM audit_log").fetchall()}
        self.assertTrue({"register", "login", "login_failed", "logout"} <= events)

    def test_public_user_has_no_hash(self):
        self.reg()
        row = self.conn.execute("SELECT * FROM users").fetchone()
        self.assertEqual(set(auth.public_user(row)), {"id", "email", "role", "email_verified"})


class TestCrossUserAccess(Base):
    def setUp(self):
        super().setUp()
        self.a = self.reg("alice@example.com", PW)
        self.b = self.reg("bob@example.com", PW2)
        self.conv_a = auth.create_conversation(self.conn, self.a, 1000.0)

    def test_other_user_cannot_read_list_touch_or_delete(self):
        self.assertIsNone(auth.get_conversation(self.conn, self.b, self.conv_a))
        self.assertEqual(auth.list_conversations(self.conn, self.b), [])
        self.assertFalse(auth.touch_conversation(self.conn, self.b, self.conv_a, 5000.0))
        self.assertFalse(auth.delete_conversation(self.conn, self.b, self.conv_a))
        mine = auth.get_conversation(self.conn, self.a, self.conv_a)
        self.assertEqual(mine["last_active_at"], 1000.0)               # untouched by B
        self.assertEqual(len(auth.list_conversations(self.conn, self.a)), 1)

    def test_not_owned_looks_identical_to_not_existing(self):
        self.assertEqual(auth.get_conversation(self.conn, self.b, self.conv_a),
                         auth.get_conversation(self.conn, self.b, "does-not-exist"))

    def test_owner_can_manage_own_conversation(self):
        self.assertTrue(auth.touch_conversation(self.conn, self.a, self.conv_a, 2000.0))
        self.assertTrue(auth.delete_conversation(self.conn, self.a, self.conv_a))
        self.assertIsNone(auth.get_conversation(self.conn, self.a, self.conv_a))

    def test_conversation_id_injection(self):
        self.assertIsNone(auth.get_conversation(self.conn, self.a, "x' OR '1'='1"))
        self.assertIsNone(auth.get_conversation(self.conn, self.b, f"{self.conv_a}' OR user_id='{self.a}"))

    def test_session_resolves_only_to_its_own_user(self):
        ta, _ = self.login("alice@example.com", PW)
        tb, _ = self.login("bob@example.com", PW2)
        self.assertEqual(auth.authenticate(self.conn, ta, FAST, 1001.0)["id"], self.a)
        self.assertEqual(auth.authenticate(self.conn, tb, FAST, 1001.0)["id"], self.b)

    def test_conversation_ids_are_not_credentials(self):
        self.assertIsNone(auth.authenticate(self.conn, self.conv_a, FAST, 1001.0))
        self.assertIsNone(auth.authenticate(self.conn, self.a, FAST, 1001.0))

    def test_deleting_account_cascades_and_leaves_others_intact(self):
        ta, _ = self.login("alice@example.com", PW)
        tb, _ = self.login("bob@example.com", PW2)
        conv_b = auth.create_conversation(self.conn, self.b, 1000.0)
        self.assertTrue(auth.delete_user(self.conn, self.a, 1500.0))
        self.assertIsNone(auth.authenticate(self.conn, ta, FAST, 1501.0))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM conversations WHERE user_id=?",
                                           (self.a,)).fetchone()[0], 0)
        self.assertEqual(auth.authenticate(self.conn, tb, FAST, 1501.0)["id"], self.b)
        self.assertIsNotNone(auth.get_conversation(self.conn, self.b, conv_b))
        events = [r["event"] for r in self.conn.execute("SELECT event FROM audit_log").fetchall()]
        self.assertIn("account_deleted", events)


class TestDatabaseFile(unittest.TestCase):
    def test_database_file_is_owner_only(self):
        import stat
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.db")
            db.connect(path).close()
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_foreign_keys_enforced(self):
        conn = db.connect(":memory:")
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            with conn:
                conn.execute("INSERT INTO conversations (id,user_id,created_at,last_active_at) VALUES ('c','nobody',1,1)")
        conn.close()


class TestWebHelpers(unittest.TestCase):
    def test_cookie_flags(self):
        kw = auth.session_cookie_kwargs(auth.AuthConfig())
        self.assertTrue(kw["httponly"])
        self.assertEqual(kw["samesite"], "lax")
        self.assertTrue(kw["secure"])
        self.assertEqual(kw["path"], "/")
        self.assertEqual(kw["max_age"], 24 * 3600)
        self.assertFalse(auth.session_cookie_kwargs(auth.AuthConfig(cookie_secure=False))["secure"])

    def test_config_from_env(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("NEURONOX_COOKIE_SECURE", None)
            os.environ.pop("NEURONOX_ALLOWED_ORIGINS", None)
            cfg = auth.AuthConfig.from_env()
            self.assertTrue(cfg.cookie_secure)
            self.assertEqual(cfg.allowed_origins, ())
        with mock.patch.dict(os.environ, {"NEURONOX_COOKIE_SECURE": "0",
                                          "NEURONOX_ALLOWED_ORIGINS": "https://a.com, https://b.com"}):
            cfg = auth.AuthConfig.from_env()
            self.assertFalse(cfg.cookie_secure)
            self.assertEqual(cfg.allowed_origins, ("https://a.com", "https://b.com"))

    def test_origin_check(self):
        ok = auth.origin_allowed
        self.assertTrue(ok(None, "localhost:8000"))                                  # non-browser client
        self.assertTrue(ok("http://localhost:8000", "localhost:8000"))
        self.assertTrue(ok("http://LOCALHOST:8000", "localhost:8000"))
        self.assertFalse(ok("http://evil.com", "localhost:8000"))
        self.assertFalse(ok("null", "localhost:8000"))
        self.assertFalse(ok("http://[::1", "localhost:8000"))                        # malformed
        self.assertFalse(ok("http://localhost:8000", None))
        self.assertTrue(ok("https://app.example.com", "internal:8000", ("https://app.example.com",)))

    def test_error_mapping(self):
        e = auth.error_to_http
        self.assertEqual(e(auth.AuthError("invalid_credentials"))[0], 401)
        self.assertEqual(e(auth.AuthError("locked"))[0], 429)
        self.assertEqual(e(auth.AuthError("email_invalid"))[0], 400)
        self.assertEqual(e(auth.AuthError("password_weak", "too short")), (400, "too short"))
        self.assertEqual(e(auth.AuthError("registration_failed"))[0], 400)


class TestStaticChecksOfFastAPIWiring(unittest.TestCase):
    """Source inspection only. These do NOT prove the routes work at runtime."""

    @staticmethod
    def func(tree, name):
        return next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)

    @staticmethod
    def depends_on(fn, dep_name):
        for d in fn.args.defaults:
            if (isinstance(d, ast.Call) and getattr(d.func, "id", "") == "Depends"
                    and d.args and getattr(d.args[0], "id", "") == dep_name):
                return True
        return False

    def test_chat_and_feedback_require_login_and_csrf_guard(self):
        app_src = read("app.py")
        app_tree = ast.parse(app_src)
        chat_fn = self.func(app_tree, "chat")
        self.assertTrue(self.depends_on(chat_fn, "current_user"))
        self.assertIn("csrf_guard", ast.get_source_segment(app_src, chat_fn.decorator_list[0]))
        feedback_src = read("api_feedback.py")
        feedback_tree = ast.parse(feedback_src)
        submit_fn = self.func(feedback_tree, "submit")
        self.assertTrue(self.depends_on(submit_fn, "current_user"))
        self.assertIn("csrf_guard", feedback_src)

    def test_chat_checks_conversation_ownership(self):
        src = read("app.py")
        self.assertIn("auth.get_conversation(conn, user[\"id\"], body.conversation_id)", src)
        self.assertIn("status_code=404", src)

    def test_all_protected_routes_use_current_user(self):
        tree = ast.parse(read("api_auth.py"))
        open_routes = {"register", "login", "logout"}
        for n in ast.walk(tree):
            if isinstance(n, ast.FunctionDef) and n.decorator_list and n.name in {
                    "logout_all", "me", "create_conversation", "list_conversations",
                    "get_conversation", "delete_conversation"}:
                self.assertTrue(self.depends_on(n, "current_user"), n.name)
        self.assertTrue(open_routes)

    def test_login_response_never_contains_token(self):
        tree = ast.parse(read("api_auth.py"))
        fn = self.func(tree, "login")
        returns = [n for n in ast.walk(fn) if isinstance(n, ast.Return)]
        self.assertEqual(len(returns), 1)
        self.assertIsInstance(returns[0].value, ast.Dict)
        self.assertEqual([k.value for k in returns[0].value.keys], ["user"])

    def test_no_logging_or_printing_in_auth_code(self):
        for name in ("auth.py", "api_auth.py", "db.py"):
            tree = ast.parse(read(name))
            names = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
            self.assertNotIn("print", names, name)
            imports = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
            self.assertNotIn("logging", imports, name)

    def test_validation_errors_do_not_echo_input(self):
        src = read("api_auth.py")
        self.assertIn("RequestValidationError", src)
        self.assertIn('"Invalid request."', src)

    def test_router_applies_csrf_guard(self):
        self.assertIn("APIRouter(dependencies=[Depends(csrf_guard)])", read("api_auth.py"))


if __name__ == "__main__":
    unittest.main()
