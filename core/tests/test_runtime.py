"""Runtime/bootstrap checks that complement the core unit and API integration suites."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mailer
import vault

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class RuntimeTests(unittest.TestCase):
    def test_missing_keyring_refuses_app_startup(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            env.pop("NEURONOX_KEYRING", None)
            env.pop("NEURONOX_KEYRING_FILE", None)
            env["NEURONOX_DB"] = str(Path(tmp) / "no-key.sqlite")
            result = subprocess.run(
                [sys.executable, "-c", "import app"], cwd=PROJECT_ROOT, env=env,
                capture_output=True, text=True, timeout=30,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Encryption keyring is not configured", result.stderr)

    def test_invalid_keyring_is_rejected(self):
        with patch.dict(os.environ, {"NEURONOX_KEYRING": "{}"}, clear=False):
            os.environ.pop("NEURONOX_KEYRING_FILE", None)
            with self.assertRaises(vault.VaultError):
                vault.load_keyring()

    def test_app_starts_without_rag_index_but_fails_closed_for_non_emergency_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            ring = json.dumps(vault.generate_keyring())
            env = os.environ.copy()
            env["NEURONOX_KEYRING"] = ring
            env.pop("NEURONOX_KEYRING_FILE", None)
            env["NEURONOX_DB"] = str(Path(tmp) / "runtime.sqlite")
            env["NEURONOX_DEV_MAIL"] = "1"
            env["NEURONOX_COOKIE_SECURE"] = "0"
            script = r'''
from fastapi.testclient import TestClient
import app, mailer
c = TestClient(app.app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 12345))
assert c.get("/").status_code == 200
assert app.embedder is None
assert c.post("/auth/register", json={"email":"runtime@example.test", "password":"Saffron river cloud 8246"}).status_code == 201
token = mailer.dev_outbox()[-1]["body"].split("verify=")[-1]
assert c.post("/auth/verify-email", json={"token":token}).status_code == 200
assert c.post("/auth/login", json={"email":"runtime@example.test", "password":"Saffron river cloud 8246"}).status_code == 200
normal = c.post("/chat", json={"message":"What is a healthy breakfast?"})
assert normal.status_code == 200 and "verified knowledge base" in normal.json()["reply"].lower()
emergency = c.post("/chat", json={"message":"I have severe chest pain"})
assert emergency.status_code == 200 and emergency.json().get("emergency") is True
print("runtime smoke passed")
'''
            result = subprocess.run(
                [sys.executable, "-c", script], cwd=PROJECT_ROOT, env=env,
                capture_output=True, text=True, timeout=45,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("runtime smoke passed", result.stdout)

    def test_smtp_rejects_partial_credentials(self):
        with patch.dict(os.environ, {
            "NEURONOX_DEV_MAIL": "0", "NEURONOX_SMTP_HOST": "smtp.example.test",
            "NEURONOX_SMTP_FROM": "no-reply@example.test", "NEURONOX_SMTP_USER": "user",
            "NEURONOX_SMTP_PASSWORD": "",
        }, clear=False):
            with self.assertRaises(mailer.MailError):
                mailer.send_email("test@example.test", "test", "body")

    def test_smtp_without_configuration_fails_closed(self):
        with patch.dict(os.environ, {"NEURONOX_DEV_MAIL": "0"}, clear=False):
            for key in ("NEURONOX_SMTP_HOST", "NEURONOX_SMTP_FROM", "NEURONOX_SMTP_USER",
                        "NEURONOX_SMTP_PASSWORD"):
                os.environ.pop(key, None)
            with self.assertRaises(mailer.MailError):
                mailer.send_email("test@example.test", "test", "body")


if __name__ == "__main__":
    unittest.main()
