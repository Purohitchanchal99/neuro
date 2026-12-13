"""Tests for consent, profile, memory, proposals, export and account deletion (Step 3).

LOCALLY TESTED (real code, in-memory SQLite): memory.py, db.py, auth.py additions.
STATIC CHECKS ONLY (source inspection, not runtime): api_memory.py, app.py wiring, static/mydata.js,
because FastAPI and a browser were not available in the build environment.
"""
import ast
import hashlib
import inspect
import json
import logging
import os
import sqlite3
import unittest
import uuid
from unittest import mock

import vault
os.environ["NEURONOX_KEYRING"] = json.dumps(vault.generate_keyring())
import auth
import db
import memory

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAST = auth.AuthConfig(scrypt_n=2 ** 4)
PW, PW2 = "correct horse battery 42", "another long passphrase 77"
T0 = 1_000_000.0
DAY = 86400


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
        self.a = auth.register(self.conn, "alice@example.com", PW, FAST, T0)
        self.b = auth.register(self.conn, "bob@example.com", PW2, FAST, T0)

    def tearDown(self):
        self.conn.close()

    def grant(self, uid, purpose="health_data", now=T0 + 1):
        if purpose == "health_data":
            with self.conn:
                self.conn.execute("UPDATE users SET email_verified_at=? WHERE id=?", (now, uid))
            if memory.get_profile(self.conn, uid)["age_group"] is None:
                memory.set_profile(self.conn, uid, {"age_group": "18_29"}, now)
        return memory.set_consent(self.conn, uid, purpose, True, memory.CONSENT_VERSION, now)

    def code(self, fn, *a, **k):
        with self.assertRaises(memory.HealthDataError) as cm:
            fn(*a, **k)
        return cm.exception.code

    def mem(self, uid, cat="allergy", val="peanuts", now=T0 + 2, **kw):
        return memory.add_memory(self.conn, uid, cat, val, now=now, **kw)[0]

    def insert_raw(self, uid, category="allergy", value="shellfish", origin="user_reported", now=T0):
        mid = str(uuid.uuid4())
        encrypted = vault.encrypt(value, owner_id=uid, table="memories", row_id=mid, field="value")
        idx = vault.blind_index(value.casefold())
        with self.conn:
            self.conn.execute(
                "INSERT INTO memories (id,user_id,category,value,value_key,origin,source,confidence,created_at,"
                "updated_at,last_confirmed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (mid, uid, category, encrypted, idx, origin, "profile_form", "certain", now, now, now))
        return mid

    def count(self, table, uid=None):
        if uid is None:
            return self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        return self.conn.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id=?", (uid,)).fetchone()[0]


class TestConsent(Base):
    def test_no_consent_by_default(self):
        state = memory.consent_state(self.conn, self.a)
        self.assertEqual({s["purpose"]: s["granted"] for s in state},
                         {"health_data": False, "conversation_memory": False})
        self.assertEqual(self.code(memory.add_memory, self.conn, self.a, "allergy", "peanuts"), "consent_required")
        self.assertEqual(self.count("memories"), 0)

    def test_consent_state_shape(self):
        for s in memory.consent_state(self.conn, self.a):
            self.assertEqual(s["current_version"], memory.CONSENT_VERSION)
            self.assertTrue(len(s["text"]) > 50)

    def test_grant_requires_current_version(self):
        for bad in [None, "", "old-version"]:
            with self.subTest(v=bad):
                self.assertEqual(self.code(memory.set_consent, self.conn, self.a, "health_data", True, bad),
                                 "invalid_version")
        self.assertTrue(self.grant(self.a)["granted"])

    def test_purposes_are_separate(self):
        self.grant(self.a, "health_data")
        self.assertTrue(self.mem(self.a, "allergy"))
        self.assertEqual(self.code(memory.add_memory, self.conn, self.a, "conversation_detail", "likes dosa"),
                         "consent_required")
        self.grant(self.a, "conversation_memory")
        self.assertTrue(self.mem(self.a, "conversation_detail", "likes dosa"))

    def test_conversation_consent_alone_does_not_allow_health_items(self):
        self.grant(self.a, "conversation_memory")
        self.assertEqual(self.code(memory.add_memory, self.conn, self.a, "medication", "x"), "consent_required")

    def test_invalid_purpose_and_value(self):
        self.assertEqual(self.code(memory.set_consent, self.conn, self.a, "marketing", True, memory.CONSENT_VERSION),
                         "invalid_purpose")
        self.assertEqual(self.code(memory.set_consent, self.conn, self.a, "health_data", "yes",
                                   memory.CONSENT_VERSION), "invalid_value")

    def test_consent_history_recorded(self):
        self.grant(self.a, now=T0 + 1)
        memory.set_consent(self.conn, self.a, "health_data", False, now=T0 + 2)
        self.grant(self.a, now=T0 + 3)
        rows = self.conn.execute("SELECT granted, ts FROM consent_events WHERE user_id=? ORDER BY ts",
                                 (self.a,)).fetchall()
        self.assertEqual([r["granted"] for r in rows], [1, 0, 1])

    def test_revoke_deletes_only_that_purposes_data(self):
        self.grant(self.a, "health_data")
        self.grant(self.a, "conversation_memory")
        self.mem(self.a, "allergy", "peanuts")
        self.mem(self.a, "conversation_detail", "likes dosa")
        result = memory.set_consent(self.conn, self.a, "health_data", False, now=T0 + 5)
        self.assertEqual(result["deleted"], 1)
        left = memory.list_memories(self.conn, self.a, now=T0 + 6)
        self.assertEqual([m["category"] for m in left], ["conversation_detail"])

    def test_revoke_deletes_pending_proposals_for_that_purpose(self):
        self.grant(self.a)
        memory.propose_memory(self.conn, self.a, "allergy", "soy", now=T0 + 2)
        memory.set_consent(self.conn, self.a, "health_data", False, now=T0 + 3)
        self.assertEqual(self.count("memory_proposals", self.a), 0)

    def test_regrant_does_not_restore_deleted_data(self):
        self.grant(self.a)
        self.mem(self.a)
        memory.set_consent(self.conn, self.a, "health_data", False, now=T0 + 3)
        self.grant(self.a, now=T0 + 4)
        self.assertEqual(memory.list_memories(self.conn, self.a, now=T0 + 5), [])

    def test_revoked_consent_blocks_every_operation(self):
        self.grant(self.a)
        mid = self.mem(self.a)["id"]
        memory.set_consent(self.conn, self.a, "health_data", False, now=T0 + 3)
        self.assertEqual(self.code(memory.add_memory, self.conn, self.a, "allergy", "soy"), "consent_required")
        self.assertEqual(self.code(memory.propose_memory, self.conn, self.a, "allergy", "soy"), "consent_required")
        self.assertEqual(self.code(memory.update_memory, self.conn, self.a, mid, "x"), "not_found")
        self.assertEqual(self.code(memory.reconfirm_memory, self.conn, self.a, mid), "not_found")
        self.assertEqual(memory.list_memories(self.conn, self.a), [])
        self.assertEqual(memory.usable_memories(self.conn, self.a), {"current": [], "needs_reconfirmation": []})

    def test_stale_rows_without_consent_are_never_returned(self):
        """Defence in depth: even if a row survives (e.g. manual DB edit), reads exclude it without consent."""
        self.insert_raw(self.a)
        self.assertEqual(memory.list_memories(self.conn, self.a, now=T0 + 1), [])
        self.assertEqual(memory.usable_memories(self.conn, self.a, now=T0 + 1)["current"], [])

    def test_changed_consent_text_requires_new_consent(self):
        self.grant(self.a)
        with self.conn:
            self.conn.execute("UPDATE consents SET version='old' WHERE user_id=?", (self.a,))
        self.assertFalse(memory.has_consent(self.conn, self.a, "health_data"))
        self.assertEqual(self.code(memory.add_memory, self.conn, self.a, "allergy", "soy"), "consent_required")
        self.assertFalse(memory.consent_state(self.conn, self.a)[0]["granted"])

    def test_one_users_consent_does_not_apply_to_another(self):
        self.grant(self.a)
        self.assertEqual(self.code(memory.add_memory, self.conn, self.b, "allergy", "soy"), "consent_required")


class TestProfile(Base):
    def test_set_and_get_without_health_consent(self):
        p = memory.set_profile(self.conn, self.a, {"display_name": "  Asha  ", "age_group": "30_44"}, T0 + 1)
        self.assertEqual((p["display_name"], p["age_group"]), ("Asha", "30_44"))
        self.assertEqual(memory.get_profile(self.conn, self.a)["display_name"], "Asha")

    def test_empty_profile(self):
        p = memory.get_profile(self.conn, self.a)
        self.assertEqual((p["display_name"], p["age_group"], p["limited_mode"]), (None, None, False))

    def test_invalid_values(self):
        self.assertEqual(self.code(memory.set_profile, self.conn, self.a, {"age_group": "teen"}), "invalid_age_group")
        for bad in ["", "   ", "x" * 51, 123, "a\x00b"]:
            with self.subTest(name=bad):
                self.assertEqual(self.code(memory.set_profile, self.conn, self.a, {"display_name": bad}),
                                 "invalid_display_name")
        self.assertEqual(self.code(memory.set_profile, self.conn, self.a, {"role": "admin"}), "invalid_value")

    def test_newline_in_name_is_flattened(self):
        self.assertEqual(memory.set_profile(self.conn, self.a, {"display_name": "A\nB"})["display_name"], "A B")

    def test_partial_update_and_clearing(self):
        memory.set_profile(self.conn, self.a, {"display_name": "Asha", "age_group": "18_29"})
        memory.set_profile(self.conn, self.a, {"age_group": "45_59"})
        p = memory.get_profile(self.conn, self.a)
        self.assertEqual((p["display_name"], p["age_group"]), ("Asha", "45_59"))
        p = memory.set_profile(self.conn, self.a, {"display_name": None})
        self.assertIsNone(p["display_name"])
        self.assertEqual(p["age_group"], "45_59")

    def test_under_18_is_limited_mode(self):
        self.assertTrue(memory.set_profile(self.conn, self.a, {"age_group": "under_18"})["limited_mode"])

    def test_profiles_are_per_user(self):
        memory.set_profile(self.conn, self.a, {"display_name": "Asha"})
        self.assertIsNone(memory.get_profile(self.conn, self.b)["display_name"])


class TestMemoryBasics(Base):
    def setUp(self):
        super().setUp()
        self.grant(self.a)

    def test_add_records_source_origin_confidence_and_dates(self):
        m, created = memory.add_memory(self.conn, self.a, "allergy", "peanuts", now=T0 + 10)
        self.assertTrue(created)
        self.assertEqual((m["category"], m["value"]), ("allergy", "peanuts"))
        self.assertEqual(m["origin"], "user_reported")
        self.assertFalse(m["clinically_verified"])
        self.assertEqual(m["source"], "profile_form")
        self.assertEqual(m["confidence"], "certain")
        self.assertEqual((m["created_at"], m["updated_at"], m["last_confirmed_at"]), (T0 + 10,) * 3)

    def test_every_category_can_be_stored_with_its_consent(self):
        self.grant(self.a, "conversation_memory")
        for cat in db.CATEGORIES:
            with self.subTest(cat=cat):
                self.assertTrue(memory.add_memory(self.conn, self.a, cat, f"item for {cat}", now=T0 + 2)[1])

    def test_invalid_category(self):
        self.assertEqual(self.code(memory.add_memory, self.conn, self.a, "genome", "x"), "invalid_category")

    def test_value_validation(self):
        for bad in ["", "   ", None, 123, "x" * 201, "\x07bell"]:
            with self.subTest(v=bad):
                self.assertEqual(self.code(memory.add_memory, self.conn, self.a, "allergy", bad), "invalid_value")

    def test_whitespace_normalised(self):
        self.assertEqual(self.mem(self.a, "allergy", "  tree \n  nuts\t")["value"], "tree nuts")

    def test_duplicate_reconfirms_instead_of_duplicating(self):
        first = self.mem(self.a, "allergy", "Peanuts", now=T0 + 2)
        m, created = memory.add_memory(self.conn, self.a, "allergy", "  peanuts ", now=T0 + 50)
        self.assertFalse(created)
        self.assertEqual(m["id"], first["id"])
        self.assertEqual(m["last_confirmed_at"], T0 + 50)
        self.assertEqual(self.count("memories", self.a), 1)

    def test_same_value_in_different_categories_is_allowed(self):
        self.assertTrue(memory.add_memory(self.conn, self.a, "allergy", "milk", now=T0 + 2)[1])
        self.assertTrue(memory.add_memory(self.conn, self.a, "diet_preference", "milk", now=T0 + 2)[1])

    def test_confidence_options(self):
        self.assertEqual(self.mem(self.a, "allergy", "soy", confidence="unsure")["confidence"], "unsure")
        self.assertEqual(self.code(memory.add_memory, self.conn, self.a, "allergy", "x", "very"), "invalid_confidence")

    def test_users_cannot_set_origin_or_edited_source(self):
        self.assertNotIn("origin", inspect.signature(memory.add_memory).parameters)
        with self.assertRaises(TypeError):
            memory.add_memory(self.conn, self.a, "allergy", "x", origin="clinician_verified")
        self.assertEqual(self.code(memory.add_memory, self.conn, self.a, "allergy", "x", "certain", "edited"),
                         "invalid_value")

    def test_database_rejects_invalid_origin_category_and_proposer(self):
        for sql in [
            "INSERT INTO memories (id,user_id,category,value,value_key,origin,source,created_at,updated_at,last_confirmed_at)"
            " VALUES ('1','%s','allergy','x','x','ai_assumed','profile_form',1,1,1)" % self.a,
            "INSERT INTO memories (id,user_id,category,value,value_key,origin,source,created_at,updated_at,last_confirmed_at)"
            " VALUES ('2','%s','genome','x','x','user_reported','profile_form',1,1,1)" % self.a,
            "INSERT INTO memory_proposals (id,user_id,category,value,value_key,proposed_by,created_at,expires_at)"
            " VALUES ('3','%s','allergy','x','x','user',1,2)" % self.a,
        ]:
            with self.subTest(sql=sql[:40]):
                with self.assertRaises(sqlite3.IntegrityError):
                    with self.conn:
                        self.conn.execute(sql)

    def test_max_memories(self):
        with mock.patch.object(memory, "MAX_MEMORIES", 3):
            for i in range(3):
                self.mem(self.a, "allergy", f"item {i}")
            self.assertEqual(self.code(memory.add_memory, self.conn, self.a, "allergy", "one more"), "too_many")


class TestFreshness(Base):
    def setUp(self):
        super().setUp()
        self.grant(self.a)

    def test_allergy_becomes_stale_after_limit(self):
        self.mem(self.a, "allergy", "peanuts", now=T0)
        limit = memory.REVALIDATE_DAYS["allergy"] * DAY
        self.assertEqual(memory.list_memories(self.conn, self.a, now=T0 + limit)[0]["freshness"], "current")
        self.assertEqual(memory.list_memories(self.conn, self.a, now=T0 + limit + 1)[0]["freshness"],
                         "needs_reconfirmation")

    def test_medicines_go_stale_faster_than_allergies(self):
        self.assertLess(memory.REVALIDATE_DAYS["medication"], memory.REVALIDATE_DAYS["allergy"])
        self.mem(self.a, "medication", "metformin", now=T0)
        self.mem(self.a, "allergy", "peanuts", now=T0)
        res = memory.usable_memories(self.conn, self.a, now=T0 + 31 * DAY)
        self.assertEqual([m["value"] for m in res["current"]], ["peanuts"])
        self.assertEqual([m["value"] for m in res["needs_reconfirmation"]], ["metformin"])

    def test_stale_items_are_never_in_current(self):
        self.mem(self.a, "condition", "hypertension", now=T0)
        res = memory.usable_memories(self.conn, self.a, now=T0 + 400 * DAY)
        self.assertEqual(res["current"], [])
        self.assertEqual(len(res["needs_reconfirmation"]), 1)

    def test_reconfirm_restores_current(self):
        m = self.mem(self.a, "medication", "metformin", now=T0)
        later = T0 + 40 * DAY
        self.assertEqual(memory.get_memory(self.conn, self.a, m["id"], later)["freshness"], "needs_reconfirmation")
        memory.reconfirm_memory(self.conn, self.a, m["id"], later)
        self.assertEqual(memory.get_memory(self.conn, self.a, m["id"], later + 1)["freshness"], "current")

    def test_edit_and_readding_also_reconfirm(self):
        m = self.mem(self.a, "medication", "metformin", now=T0)
        later = T0 + 40 * DAY
        memory.update_memory(self.conn, self.a, m["id"], "metformin 500", now=later)
        self.assertEqual(memory.get_memory(self.conn, self.a, m["id"], later)["freshness"], "current")
        later2 = later + 40 * DAY
        memory.add_memory(self.conn, self.a, "medication", "metformin 500", now=later2)
        self.assertEqual(memory.get_memory(self.conn, self.a, m["id"], later2)["freshness"], "current")

    def test_reconfirm_window_is_exposed(self):
        self.assertEqual(self.mem(self.a, "allergy")["reconfirm_after_days"], memory.REVALIDATE_DAYS["allergy"])


class TestEditDelete(Base):
    def setUp(self):
        super().setUp()
        self.grant(self.a)
        self.m = self.mem(self.a, "allergy", "peanuts", now=T0 + 2)

    def test_edit_value_marks_source_edited_and_reconfirms(self):
        m = memory.update_memory(self.conn, self.a, self.m["id"], "tree nuts", now=T0 + 99)
        self.assertEqual(m["value"], "tree nuts")
        self.assertEqual(m["source"], "edited")
        self.assertEqual((m["updated_at"], m["last_confirmed_at"], m["created_at"]), (T0 + 99, T0 + 99, T0 + 2))
        self.assertEqual(m["origin"], "user_reported")

    def test_edit_updates_duplicate_detection(self):
        memory.update_memory(self.conn, self.a, self.m["id"], "tree nuts", now=T0 + 3)
        _, created = memory.add_memory(self.conn, self.a, "allergy", "TREE NUTS", now=T0 + 4)
        self.assertFalse(created)

    def test_edit_confidence_only(self):
        m = memory.update_memory(self.conn, self.a, self.m["id"], confidence="unsure", now=T0 + 5)
        self.assertEqual((m["value"], m["confidence"]), ("peanuts", "unsure"))

    def test_edit_to_existing_value_rejected(self):
        other = self.mem(self.a, "allergy", "soy")
        self.assertEqual(self.code(memory.update_memory, self.conn, self.a, other["id"], "Peanuts"), "duplicate")
        self.assertEqual(memory.get_memory(self.conn, self.a, other["id"])["value"], "soy")

    def test_edit_validation(self):
        self.assertEqual(self.code(memory.update_memory, self.conn, self.a, self.m["id"], ""), "invalid_value")
        self.assertEqual(self.code(memory.update_memory, self.conn, self.a, self.m["id"], None, "maybe"),
                         "invalid_confidence")

    def test_edit_missing_or_foreign_memory(self):
        self.assertEqual(self.code(memory.update_memory, self.conn, self.a, "nope", "x"), "not_found")
        self.grant(self.b)
        self.assertEqual(self.code(memory.update_memory, self.conn, self.b, self.m["id"], "hacked"), "not_found")
        self.assertEqual(memory.get_memory(self.conn, self.a, self.m["id"])["value"], "peanuts")

    def test_edit_needs_valid_consent(self):
        with self.conn:
            self.conn.execute("UPDATE consents SET version='old' WHERE user_id=?", (self.a,))
        self.assertEqual(self.code(memory.update_memory, self.conn, self.a, self.m["id"], "x"), "consent_required")
        self.assertEqual(self.code(memory.reconfirm_memory, self.conn, self.a, self.m["id"]), "consent_required")

    def test_editing_clinician_verified_item_drops_verification(self):
        mid = self.insert_raw(self.a, "condition", "hypertension", origin="clinician_verified")
        self.assertTrue(memory.get_memory(self.conn, self.a, mid, T0)["clinically_verified"])
        m = memory.update_memory(self.conn, self.a, mid, "high blood pressure", now=T0 + 5)
        self.assertEqual(m["origin"], "user_reported")
        self.assertFalse(m["clinically_verified"])

    def test_delete_own(self):
        self.assertTrue(memory.delete_memory(self.conn, self.a, self.m["id"]))
        self.assertIsNone(memory.get_memory(self.conn, self.a, self.m["id"]))
        self.assertEqual(self.code(memory.delete_memory, self.conn, self.a, self.m["id"]), "not_found")

    def test_delete_foreign_memory_fails_and_keeps_it(self):
        self.grant(self.b)
        self.assertEqual(self.code(memory.delete_memory, self.conn, self.b, self.m["id"]), "not_found")
        self.assertIsNotNone(memory.get_memory(self.conn, self.a, self.m["id"]))

    def test_delete_works_even_if_consent_is_stale(self):
        with self.conn:
            self.conn.execute("UPDATE consents SET version='old' WHERE user_id=?", (self.a,))
        self.assertTrue(memory.delete_memory(self.conn, self.a, self.m["id"]))      # users can always delete


class TestOwnership(Base):
    def setUp(self):
        super().setUp()
        self.grant(self.a)
        self.grant(self.b)
        self.ma = self.mem(self.a, "allergy", "ALICEPEANUT")
        self.mb = self.mem(self.b, "allergy", "BOBGLUTEN")

    def test_lists_are_scoped(self):
        self.assertEqual([m["value"] for m in memory.list_memories(self.conn, self.a)], ["ALICEPEANUT"])
        self.assertEqual([m["value"] for m in memory.list_memories(self.conn, self.b)], ["BOBGLUTEN"])
        res = memory.usable_memories(self.conn, self.b)
        self.assertNotIn("ALICEPEANUT", json.dumps(res))

    def test_cross_user_operations_fail_identically_to_missing(self):
        ghost = "00000000-0000-0000-0000-000000000000"
        for fn, extra in [(memory.update_memory, ("x",)), (memory.reconfirm_memory, ()), (memory.delete_memory, ())]:
            with self.subTest(fn=fn.__name__):
                with self.assertRaises(memory.HealthDataError) as c1:
                    fn(self.conn, self.b, self.ma["id"], *extra)
                with self.assertRaises(memory.HealthDataError) as c2:
                    fn(self.conn, self.b, ghost, *extra)
                self.assertEqual((c1.exception.code, c1.exception.reason), (c2.exception.code, c2.exception.reason))
        self.assertEqual(memory.get_memory(self.conn, self.a, self.ma["id"])["value"], "ALICEPEANUT")

    def test_get_memory_scoped_and_injection_safe(self):
        self.assertIsNone(memory.get_memory(self.conn, self.b, self.ma["id"]))
        self.assertIsNone(memory.get_memory(self.conn, self.a, "x' OR '1'='1"))
        self.assertEqual(self.code(memory.update_memory, self.conn, self.a, "x' OR '1'='1", "y"), "not_found")
        self.assertEqual(self.code(memory.delete_memory, self.conn, self.b, f"{self.ma['id']}' OR '1'='1"),
                         "not_found")

    def test_proposals_are_scoped(self):
        p = memory.propose_memory(self.conn, self.a, "allergy", "soy", now=T0 + 3)
        self.assertEqual(memory.list_proposals(self.conn, self.b, T0 + 4), [])
        self.assertEqual(self.code(memory.approve_proposal, self.conn, self.b, p["id"], "certain", T0 + 4), "not_found")
        self.assertEqual(self.code(memory.reject_proposal, self.conn, self.b, p["id"], T0 + 4), "not_found")
        self.assertEqual(self.code(memory.approve_proposal, self.conn, self.a, "x' OR '1'='1"), "not_found")
        self.assertEqual(len(memory.list_proposals(self.conn, self.a, T0 + 4)), 1)

    def test_export_contains_only_own_data(self):
        ea = json.dumps(memory.export_user_data(self.conn, self.a, T0 + 9))
        eb = json.dumps(memory.export_user_data(self.conn, self.b, T0 + 9))
        self.assertIn("ALICEPEANUT", ea)
        self.assertNotIn("BOBGLUTEN", ea)
        self.assertNotIn("bob@example.com", ea)
        self.assertIn("BOBGLUTEN", eb)
        self.assertNotIn("ALICEPEANUT", eb)
        self.assertNotIn("alice@example.com", eb)

    def test_profile_is_scoped(self):
        memory.set_profile(self.conn, self.a, {"display_name": "AliceName"})
        self.assertNotIn("AliceName", json.dumps(memory.export_user_data(self.conn, self.b)))


class TestProposals(Base):
    def setUp(self):
        super().setUp()
        self.grant(self.a)

    def test_proposal_needs_consent_and_stores_nothing_without_it(self):
        self.assertEqual(self.code(memory.propose_memory, self.conn, self.b, "allergy", "soy"), "consent_required")
        self.assertEqual(self.count("memory_proposals", self.b), 0)

    def test_proposal_is_not_a_memory(self):
        p = memory.propose_memory(self.conn, self.a, "condition", "diabetes", now=T0 + 2)
        self.assertEqual((p["status"], p["proposed_by"]), ("pending", "assistant"))
        self.assertEqual(memory.list_memories(self.conn, self.a, now=T0 + 3), [])
        self.assertEqual(memory.usable_memories(self.conn, self.a, now=T0 + 3), {"current": [], "needs_reconfirmation": []})
        self.assertEqual(len(memory.list_proposals(self.conn, self.a, T0 + 3)), 1)

    def test_approval_creates_user_reported_memory_never_verified(self):
        p = memory.propose_memory(self.conn, self.a, "condition", "diabetes", now=T0 + 2)
        m = memory.approve_proposal(self.conn, self.a, p["id"], now=T0 + 3)
        self.assertEqual((m["source"], m["origin"], m["clinically_verified"]), ("chat_approved", "user_reported", False))
        row = self.conn.execute("SELECT proposal_id FROM memories WHERE id=?", (m["id"],)).fetchone()
        self.assertEqual(row["proposal_id"], p["id"])
        self.assertEqual(memory.list_proposals(self.conn, self.a, T0 + 4), [])
        self.assertEqual(self.conn.execute("SELECT status FROM memory_proposals WHERE id=?", (p["id"],)).fetchone()[0],
                         "approved")

    def test_approval_with_unsure_confidence(self):
        p = memory.propose_memory(self.conn, self.a, "allergy", "soy", now=T0 + 2)
        self.assertEqual(memory.approve_proposal(self.conn, self.a, p["id"], "unsure", T0 + 3)["confidence"], "unsure")

    def test_reject_creates_nothing_and_cannot_be_approved_later(self):
        p = memory.propose_memory(self.conn, self.a, "allergy", "soy", now=T0 + 2)
        self.assertTrue(memory.reject_proposal(self.conn, self.a, p["id"], T0 + 3))
        self.assertEqual(memory.list_memories(self.conn, self.a, now=T0 + 4), [])
        self.assertEqual(self.code(memory.approve_proposal, self.conn, self.a, p["id"], "certain", T0 + 5), "not_found")

    def test_double_approval_fails(self):
        p = memory.propose_memory(self.conn, self.a, "allergy", "soy", now=T0 + 2)
        memory.approve_proposal(self.conn, self.a, p["id"], now=T0 + 3)
        self.assertEqual(self.code(memory.approve_proposal, self.conn, self.a, p["id"], "certain", T0 + 4), "not_found")
        self.assertEqual(self.count("memories", self.a), 1)

    def test_expired_proposal_cannot_be_approved(self):
        p = memory.propose_memory(self.conn, self.a, "allergy", "soy", now=T0 + 2, ttl_seconds=100)
        self.assertEqual(memory.list_proposals(self.conn, self.a, T0 + 200), [])
        self.assertEqual(self.code(memory.approve_proposal, self.conn, self.a, p["id"], "certain", T0 + 200), "expired")
        self.assertEqual(self.count("memories", self.a), 0)

    def test_duplicates(self):
        p1 = memory.propose_memory(self.conn, self.a, "allergy", "soy", now=T0 + 2)
        p2 = memory.propose_memory(self.conn, self.a, "allergy", " SOY ", now=T0 + 3)
        self.assertEqual(p1["id"], p2["id"])
        self.mem(self.a, "allergy", "peanuts")
        self.assertEqual(self.code(memory.propose_memory, self.conn, self.a, "allergy", "Peanuts"), "duplicate")

    def test_approval_after_revoke_fails(self):
        p = memory.propose_memory(self.conn, self.a, "allergy", "soy", now=T0 + 2)
        memory.set_consent(self.conn, self.a, "health_data", False, now=T0 + 3)
        self.assertEqual(self.code(memory.approve_proposal, self.conn, self.a, p["id"], "certain", T0 + 4), "not_found")

    def test_approval_with_stale_consent_version_fails(self):
        p = memory.propose_memory(self.conn, self.a, "allergy", "soy", now=T0 + 2)
        with self.conn:
            self.conn.execute("UPDATE consents SET version='old' WHERE user_id=?", (self.a,))
        self.assertEqual(self.code(memory.approve_proposal, self.conn, self.a, p["id"], "certain", T0 + 3),
                         "consent_required")

    def test_conversation_details_need_conversation_consent(self):
        self.assertEqual(self.code(memory.propose_memory, self.conn, self.a, "conversation_detail", "likes dosa"),
                         "consent_required")
        self.grant(self.a, "conversation_memory")
        self.assertTrue(memory.propose_memory(self.conn, self.a, "conversation_detail", "likes dosa")["id"])

    def test_pending_limit(self):
        with mock.patch.object(memory, "MAX_PENDING_PROPOSALS", 2):
            memory.propose_memory(self.conn, self.a, "allergy", "a1", now=T0 + 2)
            memory.propose_memory(self.conn, self.a, "allergy", "a2", now=T0 + 2)
            self.assertEqual(self.code(memory.propose_memory, self.conn, self.a, "allergy", "a3", T0 + 2), "too_many")

    def test_assistant_api_cannot_set_origin(self):
        for fn in (memory.propose_memory, memory.approve_proposal):
            self.assertNotIn("origin", inspect.signature(fn).parameters)


class TestExport(Base):
    def setUp(self):
        super().setUp()
        self.grant(self.a)
        self.grant(self.a, "conversation_memory")
        memory.set_profile(self.conn, self.a, {"display_name": "Asha", "age_group": "30_44"}, T0 + 2)
        self.mem(self.a, "allergy", "peanuts", now=T0 + 3)
        memory.propose_memory(self.conn, self.a, "condition", "asthma", now=T0 + 4)
        self.cid = auth.create_conversation(self.conn, self.a, T0 + 5)
        self.token, _ = auth.login(self.conn, "alice@example.com", PW, FAST, T0 + 6)

    def test_contains_all_sections_and_is_json(self):
        data = memory.export_user_data(self.conn, self.a, now=T0 + 7)
        for key in ["account", "profile", "consents", "consent_history", "memories", "memory_proposals",
                    "conversations", "activity", "notes"]:
            self.assertIn(key, data)
        json.dumps(data)
        self.assertEqual(data["account"]["email"], "alice@example.com")
        self.assertEqual(data["profile"]["display_name"], "Asha")
        self.assertEqual(data["memories"][0]["value"], "peanuts")
        self.assertEqual(data["memory_proposals"][0]["value"], "asthma")
        self.assertEqual(data["conversations"][0]["id"], self.cid)
        self.assertEqual(len(data["consent_history"]), 2)
        self.assertIn("consent_granted", {a["event"] for a in data["activity"]})

    def test_never_contains_password_hash_or_tokens(self):
        text = json.dumps(memory.export_user_data(self.conn, self.a, now=T0 + 7))
        pw_hash = self.conn.execute("SELECT password_hash FROM users WHERE id=?", (self.a,)).fetchone()[0]
        self.assertNotIn(pw_hash, text)
        self.assertNotIn("scrypt$", text)
        self.assertNotIn(self.token, text)
        self.assertNotIn(hashlib.sha256(self.token.encode()).hexdigest(), text)
        self.assertNotIn("password", " ".join(memory.export_user_data(self.conn, self.a)["account"]))

    def test_includes_stale_items_and_is_audited(self):
        data = memory.export_user_data(self.conn, self.a, now=T0 + 400 * DAY)
        self.assertEqual(data["memories"][0]["freshness"], "needs_reconfirmation")
        events = [r["event"] for r in self.conn.execute("SELECT event FROM audit_log WHERE user_id=?", (self.a,))]
        self.assertIn("data_exported", events)

    def test_unknown_user(self):
        self.assertEqual(self.code(memory.export_user_data, self.conn, "ghost"), "not_found")


class TestAccountDeletion(Base):
    def setUp(self):
        super().setUp()
        for uid, v in [(self.a, "ALICEPEANUT"), (self.b, "BOBGLUTEN")]:
            self.grant(uid)
            self.grant(uid, "conversation_memory")
            memory.set_profile(self.conn, uid, {"display_name": "Name" + v})
            self.mem(uid, "allergy", v)
            memory.propose_memory(self.conn, uid, "condition", "cond" + v, now=T0 + 3)
            auth.create_conversation(self.conn, uid, T0 + 4)
        self.ta, _ = auth.login(self.conn, "alice@example.com", PW, FAST, T0 + 5)
        self.tb, _ = auth.login(self.conn, "bob@example.com", PW2, FAST, T0 + 5)

    def delete(self, uid=None, pw=PW, now=T0 + 10):
        return memory.delete_account(self.conn, uid or self.a, pw, FAST, now)

    def test_wrong_or_missing_password_keeps_everything(self):
        for bad in ["wrong password", "", None, 123]:
            with self.subTest(pw=bad):
                self.assertEqual(self.code(self.delete, None, bad), "bad_password")
        self.assertEqual(self.count("users", None), 2)
        self.assertEqual(self.count("memories", self.a), 1)
        self.assertIsNotNone(auth.authenticate(self.conn, self.ta, FAST, T0 + 11))

    def test_correct_password_deletes_everything_of_that_user(self):
        self.assertTrue(self.delete())
        for table in ["profiles", "consents", "consent_events", "memories", "memory_proposals",
                      "conversations", "sessions"]:
            with self.subTest(table=table):
                self.assertEqual(self.count(table, self.a), 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM users WHERE id=?", (self.a,)).fetchone()[0], 0)

    def test_other_users_data_is_untouched(self):
        self.delete()
        self.assertEqual([m["value"] for m in memory.list_memories(self.conn, self.b, now=T0 + 20)], ["BOBGLUTEN"])
        self.assertEqual(memory.get_profile(self.conn, self.b)["display_name"], "NameBOBGLUTEN")
        self.assertEqual(auth.authenticate(self.conn, self.tb, FAST, T0 + 20)["id"], self.b)
        self.assertEqual(self.count("memory_proposals", self.b), 1)
        self.assertEqual(self.count("conversations", self.b), 1)

    def test_old_session_and_login_stop_working(self):
        self.delete()
        self.assertIsNone(auth.authenticate(self.conn, self.ta, FAST, T0 + 11))
        with self.assertRaises(auth.AuthError) as cm:
            auth.login(self.conn, "alice@example.com", PW, FAST, T0 + 12)
        self.assertEqual(cm.exception.code, "invalid_credentials")

    def test_no_trace_of_user_remains(self):
        self.delete()
        dump = dump_db(self.conn)
        for needle in [self.a, "alice@example.com", "ALICEPEANUT", "NameALICEPEANUT", "condALICEPEANUT"]:
            with self.subTest(needle=needle):
                self.assertNotIn(needle, dump)
        self.assertNotIn("BOBGLUTEN", dump)
        self.assertEqual(memory.list_memories(self.conn, self.b, now=T0 + 20)[0]["value"], "BOBGLUTEN")
        rows = self.conn.execute("SELECT user_id FROM audit_log WHERE event='account_deleted'").fetchall()
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["user_id"].startswith("deleted:"))

    def test_login_attempt_rows_removed(self):
        with self.assertRaises(auth.AuthError):
            auth.login(self.conn, "alice@example.com", PW2, FAST, T0 + 8)
        self.assertEqual(self.count("login_attempts"), 1)
        self.delete()
        self.assertEqual(self.count("login_attempts"), 0)

    def test_repeated_wrong_passwords_lock_deletion(self):
        for i in range(5):
            self.assertEqual(self.code(self.delete, None, "nope", T0 + 10 + i), "bad_password")
        self.assertEqual(self.code(self.delete, None, PW, T0 + 20), "locked")
        self.assertEqual(self.count("memories", self.a), 1)
        self.assertEqual(memory.error_to_http(memory.HealthDataError("locked"))[0], 429)

    def test_cannot_delete_another_users_account_with_own_password(self):
        self.assertEqual(self.code(self.delete, self.b, PW), "bad_password")      # Alice's password, Bob's id
        self.assertEqual(self.count("users", None), 2)

    def test_email_can_be_registered_again_with_no_old_data(self):
        self.delete()
        new = auth.register(self.conn, "alice@example.com", PW, FAST, T0 + 30)
        self.assertNotEqual(new, self.a)
        self.grant(new, now=T0 + 31)
        self.assertEqual(memory.list_memories(self.conn, new, now=T0 + 32), [])


class TestNoSensitiveLeaks(Base):
    VALUES = ["ZXQ-PEANUT-9981", "ZXQ-METFORMIN-7742", "ZXQ-ASTHMA-5530", "ZXQ-NAME-1188"]

    def test_values_never_reach_audit_log_or_python_logs(self):
        records = []

        class Capture(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        root = logging.getLogger()
        handler, old = Capture(), root.level
        root.addHandler(handler)
        root.setLevel(logging.DEBUG)
        try:
            self.grant(self.a)
            memory.set_profile(self.conn, self.a, {"display_name": self.VALUES[3]})
            m = self.mem(self.a, "allergy", self.VALUES[0])
            self.mem(self.a, "medication", self.VALUES[1])
            memory.update_memory(self.conn, self.a, m["id"], self.VALUES[0] + "-edited", now=T0 + 5)
            p = memory.propose_memory(self.conn, self.a, "condition", self.VALUES[2], now=T0 + 6)
            memory.approve_proposal(self.conn, self.a, p["id"], now=T0 + 7)
            memory.export_user_data(self.conn, self.a, now=T0 + 8)
            memory.delete_memory(self.conn, self.a, m["id"], now=T0 + 9)
            memory.set_consent(self.conn, self.a, "health_data", False, now=T0 + 10)
        finally:
            root.removeHandler(handler)
            root.setLevel(old)
        audit = " ".join(str(tuple(r)) for r in self.conn.execute("SELECT * FROM audit_log").fetchall())
        for v in self.VALUES:
            self.assertNotIn(v, audit)
            self.assertNotIn(v, " ".join(records))
        events = {r["event"] for r in self.conn.execute("SELECT event FROM audit_log").fetchall()}
        self.assertTrue({"consent_granted", "memory_created", "memory_updated", "memory_proposed",
                         "proposal_approved", "data_exported", "memory_deleted", "consent_revoked"} <= events)


class TestStaticChecks(unittest.TestCase):
    """Source inspection only. These do NOT prove the routes or the UI work at runtime."""

    @staticmethod
    def routes(tree):
        return [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.decorator_list
                and "router." in ast.unparse(n.decorator_list[0])]

    @staticmethod
    def depends_on(fn, name):
        return any(isinstance(d, ast.Call) and getattr(d.func, "id", "") == "Depends"
                   and d.args and getattr(d.args[0], "id", "") == name for d in fn.args.defaults)

    def test_every_memory_route_requires_login(self):
        routes = self.routes(ast.parse(read("api_memory.py")))
        self.assertGreaterEqual(len(routes), 14)
        for fn in routes:
            self.assertTrue(self.depends_on(fn, "current_user"), fn.name)

    def test_router_has_csrf_guard_no_store_and_prefix(self):
        src = read("api_memory.py")
        self.assertIn('APIRouter(prefix="/me", dependencies=[Depends(csrf_guard), Depends(no_store)])', src)
        self.assertIn('response.headers["Cache-Control"] = "no-store"', src)

    def test_routes_never_take_a_user_id_from_the_client(self):
        for fn in self.routes(ast.parse(read("api_memory.py"))):
            self.assertNotIn("user_id", [a.arg for a in fn.args.args], fn.name)
            self.assertNotIn("owner", [a.arg for a in fn.args.args], fn.name)

    def test_request_models_cannot_set_origin_source_or_owner(self):
        tree = ast.parse(read("api_memory.py"))
        for cls in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
            fields = {s.target.id for s in cls.body if isinstance(s, ast.AnnAssign)}
            for forbidden in ("origin", "source", "user_id", "status", "proposed_by", "verified"):
                self.assertNotIn(forbidden, fields, cls.name)

    def test_account_deletion_requires_password_and_confirmation(self):
        src = read("api_memory.py")
        self.assertIn("class DeleteAccountIn", src)
        self.assertIn("password: str", src)
        self.assertIn('@router.post("/account/delete")', src)
        self.assertIn("confirm_required", src)
        self.assertIn("memory.delete_account(conn, user[\"id\"], body.password, CFG)", src)

    def test_export_is_attachment_and_not_cached(self):
        src = read("api_memory.py")
        self.assertIn("attachment; filename=", src)
        self.assertIn('"Cache-Control": "no-store"', src)

    def test_no_print_or_logging_in_new_modules(self):
        for name in ("memory.py", "api_memory.py"):
            tree = ast.parse(read(name))
            calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
            self.assertNotIn("print", calls, name)
            imports = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
            self.assertNotIn("logging", imports, name)

    def test_app_includes_memory_router_and_rag_code_untouched(self):
        src = read("app.py")
        self.assertIn("app.include_router(memory_router)", src)
        for kept in ("retrieve(", "generate_llm", "SentenceTransformer", "SYSTEM_PROMPT", "patient_context.build_patient_context"):
            self.assertIn(kept, src)

    def test_ui_never_uses_html_injection_apis(self):
        for name in ("static/mydata.js", "static/index.html"):
            src = read(name)
            for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
                self.assertNotIn(bad, src, f"{name} uses {bad}")


if __name__ == "__main__":
    unittest.main()
