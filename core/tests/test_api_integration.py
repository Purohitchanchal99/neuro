import json
import os
import tempfile
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import vault
os.environ["NEURONOX_KEYRING"] = json.dumps(vault.generate_keyring())
os.environ["NEURONOX_DEV_MAIL"] = "1"
os.environ["NEURONOX_COOKIE_SECURE"] = "0"

import db
import mailer
import feedback
import api_auth
import api_memory
import api_feedback


class APIIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.path = tempfile.mktemp(suffix=".sqlite")
        db.DB_PATH = self.path
        mailer.clear_dev_outbox()
        app = FastAPI()
        app.include_router(api_auth.router)
        app.include_router(api_memory.router)
        app.include_router(api_feedback.router)
        api_auth.install_error_handlers(app)
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        if os.path.exists(self.path):
            os.unlink(self.path)
        db.DB_PATH = "neuronox.db"

    def register_verify_login(self, email, password):
        r = self.client.post("/auth/register", json={"email":email,"password":password})
        self.assertEqual(r.status_code, 201, r.text)
        msg = mailer.dev_outbox()[-1]
        token = msg["body"].split("verify=")[1]
        r = self.client.post("/auth/verify-email", json={"token":token})
        self.assertEqual(r.status_code, 200, r.text)
        r = self.client.post("/auth/login", json={"email":email,"password":password})
        self.assertEqual(r.status_code, 200, r.text)

    def test_live_http_registration_verification_consent_memory_and_feedback(self):
        self.register_verify_login("live@example.com", "correct horse battery 42")
        r = self.client.put("/me/profile", json={"age_group":"18_29"})
        self.assertEqual(r.status_code, 200, r.text)
        r = self.client.put("/me/consents/health_data",
                            json={"granted":True,"version":api_memory.memory.CONSENT_VERSION})
        self.assertEqual(r.status_code, 200, r.text)
        r = self.client.post("/me/memories", json={"category":"allergy","value":"peanuts"})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(self.client.get("/me/memories").json()["memories"][0]["value"], "peanuts")

        conv = self.client.post("/conversations").json()["id"]
        conn = db.connect()
        try:
            feedback.record_reply(conn, self.client.cookies.get("nx_session") and
                                  __import__("auth").authenticate(conn, self.client.cookies.get("nx_session"))["id"],
                                  conv, "reply-live")
        finally:
            conn.close()
        r = self.client.post("/feedback", json={"id":"reply-live","rating":"good","doctor_comment":"private note"})
        self.assertEqual(r.status_code, 200, r.text)
        item = self.client.get("/me/feedback").json()["feedback"][0]
        self.assertEqual(item["doctor_comment"], "private note")

        self.client.post("/auth/logout")
        r = self.client.post("/auth/register",
                             json={"email":"other@example.com","password":"cobalt river mango 7788"})
        self.assertEqual(r.status_code, 201, r.text)
        token = mailer.dev_outbox()[-1]["body"].split("verify=")[1]
        self.assertEqual(self.client.post("/auth/verify-email", json={"token":token}).status_code, 200)
        r = self.client.post("/auth/login",
                             json={"email":"other@example.com","password":"cobalt river mango 7788"})
        self.assertEqual(r.status_code, 200, r.text)
        denied = self.client.post("/feedback", json={"id":"reply-live","rating":"bad"})
        self.assertEqual(denied.status_code, 404)


    def test_password_reset_revokes_session_over_http(self):
        self.register_verify_login("reset@example.com", "correct horse battery 42")
        old_cookie = self.client.cookies.get("nx_session")
        self.client.post("/auth/forgot-password", json={"email":"reset@example.com"})
        token = mailer.dev_outbox()[-1]["body"].split("reset=")[1]
        r = self.client.post("/auth/reset-password",
                             json={"token":token,"new_password":"new secure password 7788"})
        self.assertEqual(r.status_code, 200, r.text)
        me = self.client.get("/auth/me")
        self.assertEqual(me.status_code, 401)
        login = self.client.post("/auth/login",
                                 json={"email":"reset@example.com","password":"new secure password 7788"})
        self.assertEqual(login.status_code, 200, login.text)


if __name__ == "__main__":
    unittest.main()
