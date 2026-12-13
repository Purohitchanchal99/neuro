import unittest

import auth
import db


class EmailFlowTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        self.cfg = auth.AuthConfig(scrypt_n=2**4)
        self.uid = auth.register(self.conn, "email@example.com", "correct horse battery 42", self.cfg, now=1000)

    def tearDown(self):
        self.conn.close()

    def test_verification_token_is_single_use(self):
        token = auth.issue_email_token(self.conn, self.uid, "verify_email", now=1001)
        self.assertTrue(auth.verify_email_token(self.conn, token, now=1002))
        with self.assertRaises(auth.AuthError):
            auth.verify_email_token(self.conn, token, now=1003)
        self.assertIsNotNone(self.conn.execute("SELECT email_verified_at FROM users WHERE id=?",
                                               (self.uid,)).fetchone()[0])

    def test_verification_token_expires(self):
        token = auth.issue_email_token(self.conn, self.uid, "verify_email", ttl_seconds=10, now=1000)
        with self.assertRaises(auth.AuthError):
            auth.verify_email_token(self.conn, token, now=1010)

    def test_login_is_allowed_before_verification(self):
        token, user = auth.login(self.conn, "email@example.com", "correct horse battery 42", self.cfg, now=1001)
        self.assertTrue(token)
        self.assertFalse(user["email_verified"])

    def test_password_reset_revokes_all_sessions_and_is_single_use(self):
        session, _ = auth.login(self.conn, "email@example.com", "correct horse battery 42", self.cfg, now=1001)
        reset = auth.request_password_reset(self.conn, "email@example.com", now=1002)
        self.assertTrue(reset)
        auth.reset_password(self.conn, reset, "different secure phrase 7788", self.cfg, now=1003)
        self.assertIsNone(auth.authenticate(self.conn, session, self.cfg, now=1004))
        with self.assertRaises(auth.AuthError):
            auth.reset_password(self.conn, reset, "yet another secure phrase 99", self.cfg, now=1005)
        self.assertTrue(auth.login(self.conn, "email@example.com", "different secure phrase 7788",
                                   self.cfg, now=1006)[0])

    def test_unknown_email_reset_is_generic(self):
        self.assertIsNone(auth.request_password_reset(self.conn, "nobody@example.com", now=1001))

    def test_email_token_resend_has_cooldown(self):
        auth.issue_email_token(self.conn, self.uid, "verify_email", now=1000)
        with self.assertRaises(auth.AuthError) as e:
            auth.issue_email_token(self.conn, self.uid, "verify_email", now=1059)
        self.assertEqual(e.exception.code, "rate_limited")


if __name__ == "__main__":
    unittest.main()
