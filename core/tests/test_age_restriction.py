import json
import os
import unittest

import vault
os.environ["NEURONOX_KEYRING"] = json.dumps(vault.generate_keyring())
import auth
import db
import memory


class AgeRestrictionTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        self.cfg = auth.AuthConfig(scrypt_n=2**4)
        self.uid = auth.register(self.conn, "adult@example.com", "correct horse battery 42", self.cfg)
        with self.conn:
            self.conn.execute("UPDATE users SET email_verified_at=? WHERE id=?", (1000, self.uid))

    def tearDown(self):
        self.conn.close()

    def grant(self):
        return memory.set_consent(self.conn, self.uid, "health_data", True, memory.CONSENT_VERSION)

    def test_age_undeclared_is_blocked(self):
        with self.assertRaises(memory.HealthDataError) as e:
            self.grant()
        self.assertEqual(e.exception.code, "adult_age_required")

    def test_under_18_is_blocked(self):
        memory.set_profile(self.conn, self.uid, {"age_group":"under_18"})
        with self.assertRaises(memory.HealthDataError) as e:
            self.grant()
        self.assertEqual(e.exception.code, "adult_age_required")

    def test_unverified_email_is_blocked(self):
        with self.conn:
            self.conn.execute("UPDATE users SET email_verified_at=NULL WHERE id=?", (self.uid,))
        memory.set_profile(self.conn, self.uid, {"age_group":"18_29"})
        with self.assertRaises(memory.HealthDataError) as e:
            self.grant()
        self.assertEqual(e.exception.code, "email_verification_required")

    def test_verified_adult_can_enable_health_consent(self):
        memory.set_profile(self.conn, self.uid, {"age_group":"18_29"})
        self.assertTrue(self.grant()["granted"])


if __name__ == "__main__":
    unittest.main()
