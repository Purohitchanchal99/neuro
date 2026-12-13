import json
import os
import tempfile
import unittest
from pathlib import Path

import privacy


class PrivacyTests(unittest.TestCase):
    def test_log_event_whitelists_only_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "logs.jsonl"
            privacy.log_event("chat_reply", path=str(p), question="private symptom",
                              answer="private diagnosis", source_count=2, status="ok")
            row = json.loads(p.read_text())
            self.assertNotIn("question", row)
            self.assertNotIn("answer", row)
            self.assertEqual(row["source_count"], 2)
            self.assertEqual(row["status"], "ok")
            self.assertEqual(os.stat(p).st_mode & 0o777, 0o600)

    def test_logging_filter_redacts_arbitrary_messages_and_tracebacks(self):
        filt = privacy.MetadataOnlyFilter()
        record = __import__("logging").LogRecord("x", 40, "x.py", 1, "patient has chest pain", (), None)
        record.exc_info = (ValueError, ValueError("private"), None)
        self.assertTrue(filt.filter(record))
        self.assertEqual(record.getMessage(), "[redacted non-metadata log]")
        self.assertIsNone(record.exc_info)

    def test_uvicorn_access_filter_preserves_formatter_shape_without_sensitive_path(self):
        import logging
        filt = privacy.MetadataOnlyFilter()
        record = logging.LogRecord("uvicorn.access", 20, "server.py", 1,
                                   '%s - "%s %s HTTP/%s" %d',
                                   ("127.0.0.1", "POST", "/auth/reset?token=secret", "1.1", 200), None)
        self.assertTrue(filt.filter(record))
        self.assertEqual(len(record.args), 5)
        rendered = record.getMessage()
        self.assertNotIn("127.0.0.1", rendered)
        self.assertNotIn("secret", rendered)
        self.assertIn("GET / HTTP/1.1", rendered)

    def test_logging_filter_allows_only_explicit_metadata(self):
        filt = privacy.MetadataOnlyFilter()
        record = __import__("logging").LogRecord("x", 20, "x.py", 1, "ignored", (), None)
        record.neuronox_metadata = {"source_count": 2, "question": "private symptom"}
        self.assertTrue(filt.filter(record))
        self.assertIn('"source_count":2', record.getMessage())
        self.assertNotIn("private symptom", record.getMessage())

    def test_legacy_logs_are_replaced_with_allowlisted_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "logs.jsonl"
            p.write_text(json.dumps({"q":"secret symptom","a":"secret response","doctor_comment":"secret",
                                     "emergency":True,"safety_level":"high","sources":["ICMR"]}) + "\n")
            result = privacy.sanitize_legacy_logs(str(p))
            text = p.read_text()
            self.assertEqual(result["kept"], 1)
            self.assertNotIn("secret", text)
            self.assertNotIn("ICMR", text)
            self.assertIn('"emergency":true', text)


if __name__ == "__main__":
    unittest.main()
