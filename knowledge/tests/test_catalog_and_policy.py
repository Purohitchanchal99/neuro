import json
import unittest

from neuronox_knowledge import catalog as cat
from neuronox_knowledge import policy
from neuronox_knowledge.constants import PROFESSIONS
from neuronox_knowledge.errors import CatalogError
from neuronox_knowledge.jsonschema_lite import validate
from neuronox_knowledge.schemas_gen import catalog_schema, source_schema

from helpers import REPO, Env, fixture_entry


class ShippedCatalog(unittest.TestCase):
    def test_shipped_catalog_is_valid(self):
        _, entries = cat.load_validated(REPO / "catalog" / "sources.json")
        self.assertGreaterEqual(len(entries), 10)

    def test_honesty_guard_nothing_verified_or_approved_or_eligible(self):
        _, entries = cat.load_validated(REPO / "catalog" / "sources.json")
        for e in entries:
            self.assertEqual(e["permission_status"], "UNASSESSED", e["source_id"])
            self.assertFalse(e["licence_verified"], e["source_id"])
            self.assertFalse(e["approved_for_retrieval"], e["source_id"])
            self.assertTrue(policy.download_gate(e), e["source_id"])
            self.assertIsNone(e["download_url"], e["source_id"])

    def test_no_profession_mixing_in_shipped_catalog(self):
        _, entries = cat.load_validated(REPO / "catalog" / "sources.json")
        for e in entries:
            if e["profession"] != "shared":
                self.assertEqual(e["applicable_professions"], [])

    def test_catalog_envelope_schema(self):
        env = json.loads((REPO / "catalog" / "sources.json").read_text())
        schema = catalog_schema()
        self.assertEqual(validate(env, schema), [])


class Policy(unittest.TestCase):
    def test_fully_verified_entry_passes(self):
        self.assertEqual(policy.download_gate(fixture_entry()), [])

    def test_each_requirement_blocks(self):
        cases = {
            "permission_status": "C", "licence_verified": False, "commercial_use_allowed": None,
            "AI_ingestion_allowed": False, "source_verified": False, "download_url": None,
            "licence_url": None, "licence_notes": "short", "licence_snapshot_sha256": None,
            "licence_verified_by": None, "verification_date": None,
        }
        for field, val in cases.items():
            e = fixture_entry(**{field: val})
            self.assertTrue(policy.download_gate(e), f"{field}={val!r} should block")

    def test_free_to_read_is_not_enough(self):
        e = fixture_entry(permission_status="C", licence_verified=False, commercial_use_allowed=None,
                          AI_ingestion_allowed=None, free_to_read=True)
        self.assertTrue(policy.download_gate(e))
        self.assertEqual(policy.derive_access_class(e), "free_to_read_only")

    def test_access_classes(self):
        self.assertEqual(policy.derive_access_class(fixture_entry()), "reusable")
        for tier, cls in (("D", "permission_required"), ("E", "not_permitted"), ("UNASSESSED", "unassessed")):
            self.assertEqual(policy.derive_access_class({"permission_status": tier}), cls)

    def test_approval_requires_clinical_review(self):
        e = fixture_entry()
        self.assertIn("clinical review not completed", policy.approval_gate(e))
        e.update(clinical_review_status="reviewed", clinical_reviewer="Dr Test", clinical_review_date="2026-02-01")
        self.assertEqual(policy.approval_gate(e), [])

    def test_datasets_never_approvable_in_phase1(self):
        e = fixture_entry(resource_type="dataset", clinical_review_status="reviewed",
                          clinical_reviewer="Dr T", clinical_review_date="2026-02-01")
        self.assertTrue(policy.approval_gate(e))


class Validation(unittest.TestCase):
    def errs(self, **over):
        return cat.validate_entries([cat.normalize(fixture_entry(**over))])

    def test_valid_fixture(self):
        self.assertEqual(self.errs(), [])

    def test_tier_ab_requires_verification(self):
        self.assertTrue(self.errs(licence_verified=False))

    def test_tier_c_cannot_claim_ai_permission(self):
        self.assertTrue(self.errs(permission_status="C", licence_verified=False))

    def test_unknown_country_rejected(self):
        self.assertTrue(any("unknown country" in e for e in self.errs(country="Atlantis")))

    def test_shared_needs_applicable_and_others_forbid_it(self):
        self.assertTrue(self.errs(profession="shared", applicable_professions=[]))
        self.assertTrue(self.errs(applicable_professions=["nurse"]))

    def test_approved_without_review_rejected(self):
        self.assertTrue(self.errs(approved_for_retrieval=True))

    def test_non_https_download_url_rejected(self):
        self.assertTrue(self.errs(download_url="http://x.test/a.pdf"))

    def test_bad_filename_rejected(self):
        self.assertTrue(self.errs(filename="../evil.pdf"))

    def test_duplicate_ids_rejected(self):
        e = cat.normalize(fixture_entry())
        self.assertTrue(any("duplicate" in x for x in cat.validate_entries([e, dict(e)])))

    def test_unknown_field_rejected(self):
        e = cat.normalize(fixture_entry())
        e["surprise"] = 1
        self.assertTrue(cat.validate_entries([e]))

    def test_update_source_refuses_invalid_and_leaves_file_unchanged(self):
        env = Env([fixture_entry()])
        try:
            before = env.settings.catalog_path.read_text()
            with self.assertRaises(CatalogError):
                cat.update_source(env.settings.catalog_path, "test-verified-book", {"approved_for_retrieval": True})
            self.assertEqual(before, env.settings.catalog_path.read_text())
        finally:
            env.close()

    def test_profession_classification_axes_are_separate(self):
        cls = {v[1] for v in PROFESSIONS.values()}
        self.assertEqual(len(cls), 10)
        for needed in ("ophthalmology", "optometry", "dietetics", "general_medicine"):
            self.assertIn(needed, cls)
        e = cat.with_derived(cat.normalize(fixture_entry(profession="optometrist")))
        self.assertEqual(e["classification"], "optometry")


if __name__ == "__main__":
    unittest.main()
