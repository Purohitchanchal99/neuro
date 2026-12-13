import json
import os
import unittest

import vault
os.environ["NEURONOX_KEYRING"] = json.dumps(vault.generate_keyring())
import auth
import db
import feedback
import memory


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        cfg = auth.AuthConfig(scrypt_n=2**4)
        self.a = auth.register(self.conn, "a@example.com", "correct horse battery 42", cfg)
        self.b = auth.register(self.conn, "b@example.com", "another long passphrase 77", cfg)
        self.conv = auth.create_conversation(self.conn, self.a)
        feedback.record_reply(self.conn, self.a, self.conv, "reply-a")

    def tearDown(self):
        self.conn.close()

    def test_owner_can_submit_and_read_feedback(self):
        item = feedback.submit_feedback(self.conn, self.a, "reply-a", "bad", "private clinician note")
        self.assertEqual(item["rating"], "bad")
        stored = self.conn.execute("SELECT doctor_comment FROM feedback").fetchone()[0]
        self.assertNotIn("private clinician note", stored)
        self.assertEqual(feedback.list_feedback(self.conn, self.a)[0]["doctor_comment"], "private clinician note")

    def test_other_user_cannot_submit_feedback_for_reply(self):
        with self.assertRaises(feedback.FeedbackError):
            feedback.submit_feedback(self.conn, self.b, "reply-a", "good")

    def test_other_user_cannot_delete_feedback(self):
        item = feedback.submit_feedback(self.conn, self.a, "reply-a", "good")
        self.assertFalse(feedback.delete_feedback(self.conn, self.b, item["id"]))
        self.assertTrue(feedback.delete_feedback(self.conn, self.a, item["id"]))

    def test_reply_must_belong_to_user(self):
        with self.assertRaises(feedback.FeedbackError):
            feedback.record_reply(self.conn, self.b, self.conv, "reply-b")

    def test_feedback_is_in_user_data_export(self):
        feedback.submit_feedback(self.conn, self.a, "reply-a", "bad", "private note")
        data = memory.export_user_data(self.conn, self.a)
        self.assertEqual(data["feedback"][0]["doctor_comment"], "private note")


if __name__ == "__main__":
    unittest.main()
