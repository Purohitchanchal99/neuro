import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import source_registry as sr


class SourceRegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "knowledge"
        self.root.mkdir()
        self.file = self.root / "guidelines" / "sample.txt"
        self.file.parent.mkdir()
        self.file.write_text("Clinician-reviewed source content " * 20, encoding="utf-8")
        self.registry = self.root / "sources.json"
        self.patch = patch.object(sr, "KNOWLEDGE_DIR", self.root)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def register(self, **kwargs):
        defaults = dict(file="guidelines/sample.txt", title="Sample clinical source",
                        licence_name="CC BY 4.0", licence_url="https://example.org/licence",
                        commercial_use="yes", ai_ingestion_permission="granted",
                        review_status="pending", registry_path=self.registry)
        defaults.update(kwargs)
        return sr.register_source(**defaults)

    def test_new_registry_empty(self):
        self.assertEqual(sr.load_registry(self.registry), {"schema_version": 1, "sources": []})

    def test_approved_commercial_source_is_eligible(self):
        record = self.register()
        sr.update_review("guidelines/sample.txt", "approved", "Dr Reviewer", "2026-12-10", self.registry)
        eligible = sr.eligible_sources(self.registry)
        self.assertIn("guidelines/sample.txt", eligible)
        self.assertEqual(eligible["guidelines/sample.txt"]["source_id"], record["source_id"])

    def test_ai_ingestion_permission_must_be_explicit(self):
        self.register(ai_ingestion_permission="unknown")
        with self.assertRaisesRegex(sr.RegistryError, "AI/LLM ingestion"):
            sr.update_review("guidelines/sample.txt", "approved", "Dr Reviewer", registry_path=self.registry)

    def test_ai_ingestion_permission_required_blocks_approval(self):
        self.register(ai_ingestion_permission="permission_required")
        with self.assertRaisesRegex(sr.RegistryError, "AI/LLM ingestion"):
            sr.update_review("guidelines/sample.txt", "approved", "Dr Reviewer", registry_path=self.registry)

    def test_unknown_rights_cannot_be_approved(self):
        self.register(commercial_use="unknown")
        with self.assertRaises(sr.RegistryError):
            sr.update_review("guidelines/sample.txt", "approved", "Dr Reviewer", registry_path=self.registry)

    def test_permission_required_cannot_be_approved_until_confirmed(self):
        self.register(commercial_use="permission_required", permission_reference="request sent")
        with self.assertRaises(sr.RegistryError):
            sr.update_review("guidelines/sample.txt", "approved", "Dr Reviewer", registry_path=self.registry)

    def test_source_without_ai_ingestion_clearance_is_not_eligible(self):
        self.register(ai_ingestion_permission="unknown")
        data = sr.load_registry(self.registry)
        data["sources"][0]["review_status"] = "approved"
        data["sources"][0]["reviewer"] = "Dr Reviewer"
        sr.save_registry(data, self.registry)
        self.assertEqual(sr.eligible_sources(self.registry), {})

    def test_pending_source_is_not_eligible(self):
        self.register(review_status="pending")
        self.assertEqual(sr.eligible_sources(self.registry), {})

    def test_rejected_source_is_not_eligible(self):
        self.register()
        sr.update_review("guidelines/sample.txt", "rejected", "Dr Reviewer", registry_path=self.registry)
        self.assertEqual(sr.eligible_sources(self.registry), {})

    def test_no_commercial_rights_cannot_be_approved(self):
        self.register(commercial_use="no")
        with self.assertRaises(sr.RegistryError):
            sr.update_review("guidelines/sample.txt", "approved", "Dr Reviewer", registry_path=self.registry)

    def test_approved_requires_licence_evidence(self):
        self.register(licence_name="", permission_reference="")
        with self.assertRaises(sr.RegistryError):
            sr.update_review("guidelines/sample.txt", "approved", "Dr Reviewer", registry_path=self.registry)

    def test_review_can_approve_registered_cleared_source(self):
        self.register(review_status="pending")
        result = sr.update_review("guidelines/sample.txt", "approved", "Dr Reviewer", "2026-12-10", self.registry)
        self.assertEqual(result["review_status"], "approved")
        self.assertEqual(len(sr.eligible_sources(self.registry)), 1)

    def test_review_cannot_approve_without_commercial_rights(self):
        self.register(review_status="pending", commercial_use="unknown")
        with self.assertRaises(sr.RegistryError):
            sr.update_review("guidelines/sample.txt", "approved", "Dr Reviewer", registry_path=self.registry)

    def test_changed_file_is_blocked_until_reregistered(self):
        self.register()
        self.file.write_text("Changed content " * 20, encoding="utf-8")
        self.assertEqual(sr.eligible_sources(self.registry), {})

    def test_registration_increments_version_after_content_change(self):
        first = self.register()
        sr.update_review("guidelines/sample.txt", "approved", "Dr Reviewer", registry_path=self.registry)
        self.file.write_text("Updated source content " * 20, encoding="utf-8")
        second = self.register()
        self.assertEqual(second["version"], first["version"] + 1)
        self.assertNotEqual(second["sha256"], first["sha256"])
        self.assertEqual(second["review_status"], "pending")

    def test_registration_cannot_skip_separate_review_step(self):
        with self.assertRaisesRegex(sr.RegistryError, "separate review command"):
            self.register(review_status="approved")

    def test_approval_requires_named_reviewer(self):
        self.register()
        with self.assertRaisesRegex(sr.RegistryError, "named reviewer"):
            sr.update_review("guidelines/sample.txt", "approved", "  ", registry_path=self.registry)

    def test_path_traversal_is_rejected(self):
        with self.assertRaises(sr.RegistryError):
            self.register(file="../outside.txt")

    def test_missing_file_is_rejected(self):
        with self.assertRaises(sr.RegistryError):
            self.register(file="guidelines/missing.pdf")

    def test_corrupt_registry_fails_closed(self):
        self.registry.write_text("{broken", encoding="utf-8")
        with self.assertRaises(sr.RegistryError):
            sr.load_registry(self.registry)

    def test_registry_save_is_valid_json(self):
        self.register()
        data = json.loads(self.registry.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["sources"]), 1)


if __name__ == "__main__":
    unittest.main()
