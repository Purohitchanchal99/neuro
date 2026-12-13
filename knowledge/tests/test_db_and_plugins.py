import sqlite3
import unittest

from neuronox_knowledge import registry
from neuronox_knowledge.countries import CountryPlugin, all_plugins, get_plugin, register, unregister

from helpers import Env, fixture_entry


class DbGates(unittest.TestCase):
    def setUp(self):
        self.env = Env([fixture_entry()])
        self.env.sync()

    def tearDown(self):
        self.env.close()

    def test_trigger_blocks_approval_without_review(self):
        with self.assertRaises(sqlite3.DatabaseError):
            self.env.conn.execute("UPDATE sources SET approved_for_retrieval=1 WHERE source_id='test-verified-book'")

    def test_trigger_blocks_approval_when_not_ab(self):
        self.env.conn.execute("UPDATE sources SET clinical_review_status='reviewed' WHERE source_id='test-verified-book'")
        self.env.conn.execute("UPDATE sources SET permission_status='C' WHERE source_id='test-verified-book'")
        with self.assertRaises(sqlite3.DatabaseError):
            self.env.conn.execute("UPDATE sources SET approved_for_retrieval=1 WHERE source_id='test-verified-book'")

    def test_default_not_approved(self):
        row = registry.get_source(self.env.conn, "test-verified-book")
        self.assertFalse(row["approved_for_retrieval"])

    def test_sync_is_idempotent_and_preserves_state(self):
        registry.set_state(self.env.conn, "test-verified-book", download_status="downloaded", checksum_sha256="a" * 64)
        s = self.env.sync()
        self.assertEqual((s["inserted"], s["updated"]), (0, 0))
        self.assertEqual(registry.get_source(self.env.conn, "test-verified-book")["checksum_sha256"], "a" * 64)

    def test_orphan_is_reported(self):
        self.env.set_catalog([fixture_entry(source_id="test-other-book", title="Other")])
        s = self.env.sync()
        self.assertEqual(s["orphaned"], ["test-verified-book"])

    def test_audit_log_records_licence_change(self):
        self.env.set_catalog([fixture_entry(licence_verified=False, permission_status="C",
                                            commercial_use_allowed=None, AI_ingestion_allowed=None)])
        self.env.sync()
        rows = self.env.conn.execute("SELECT detail FROM audit_log WHERE event='catalog_update'").fetchall()
        self.assertTrue(any("licence_verified" in r["detail"] for r in rows))


class Plugins(unittest.TestCase):
    def test_builtin_plugins(self):
        self.assertTrue({"India", "USA", "Shared"} <= set(all_plugins()))

    def test_add_country_without_touching_core(self):
        plugin = CountryPlugin(key="Germany", name="Germany", iso_code="DE", default_languages=("de", "en"))
        register(plugin)
        try:
            env = Env([fixture_entry(source_id="test-de-book", country="Germany", language="de")])
            try:
                env.sync()
                self.assertEqual(registry.get_source(env.conn, "test-de-book")["country"], "Germany")
                path = get_plugin("Germany").storage_dir(env.settings.knowledge_root, "nurse", "x")
                self.assertEqual(path.parts[-3:], ("Germany", "nurse", "x"))
            finally:
                env.close()
        finally:
            unregister("Germany")
        self.assertIsNone(get_plugin("Germany"))

    def test_duplicate_plugin_registration_refused(self):
        with self.assertRaises(ValueError):
            register(get_plugin("India"))


if __name__ == "__main__":
    unittest.main()
