import os
import sqlite3
import unittest

import vault


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.ring = vault.generate_keyring()

    def test_encrypt_decrypt_round_trip(self):
        token = vault.encrypt("peanut allergy", owner_id="u1", table="memories",
                              row_id="m1", field="value", keyring=self.ring)
        self.assertTrue(token.startswith("nxenc1:"))
        self.assertEqual(vault.decrypt(token, owner_id="u1", table="memories",
                                       row_id="m1", field="value", keyring=self.ring), "peanut allergy")

    def test_ciphertext_is_bound_to_owner_row_and_field(self):
        token = vault.encrypt("secret", owner_id="u1", table="memories",
                              row_id="m1", field="value", keyring=self.ring)
        for kwargs in [
            {"owner_id":"u2","table":"memories","row_id":"m1","field":"value"},
            {"owner_id":"u1","table":"memories","row_id":"m2","field":"value"},
            {"owner_id":"u1","table":"memories","row_id":"m1","field":"other"},
        ]:
            with self.assertRaises(vault.VaultError):
                vault.decrypt(token, keyring=self.ring, **kwargs)

    def test_tampering_fails(self):
        token = vault.encrypt("secret", owner_id="u1", table="memories",
                              row_id="m1", field="value", keyring=self.ring)
        parts = token.split(":")
        parts[-1] = vault._b64e(b"tampered")
        with self.assertRaises(vault.VaultError):
            vault.decrypt(":".join(parts), owner_id="u1", table="memories",
                          row_id="m1", field="value", keyring=self.ring)

    def test_blind_index_is_keyed(self):
        ring2 = vault.generate_keyring()
        self.assertEqual(vault.blind_index("Peanuts", keyring=self.ring),
                         vault.blind_index("peanuts", keyring=self.ring))
        self.assertNotEqual(vault.blind_index("peanuts", keyring=self.ring),
                            vault.blind_index("peanuts", keyring=ring2))

    def test_migration_is_atomic_and_idempotent(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript("""
        CREATE TABLE memories(id TEXT,user_id TEXT,value TEXT,value_key TEXT);
        CREATE TABLE memory_proposals(id TEXT,user_id TEXT,value TEXT,value_key TEXT);
        CREATE TABLE profiles(user_id TEXT,display_name TEXT,age_group TEXT);
        CREATE TABLE schema_versions(version INTEGER PRIMARY KEY, applied_at REAL);
        CREATE TABLE feedback(id TEXT,user_id TEXT,doctor_comment TEXT);
        INSERT INTO memories VALUES('m1','u1','Peanuts','peanuts');
        INSERT INTO memory_proposals VALUES('p1','u1','Asthma','asthma');
        INSERT INTO profiles VALUES('u1','Alice','18_29');
        INSERT INTO feedback VALUES('f1','u1','clinician comment');
        """)
        counts = vault.migrate_plaintext(conn, self.ring)
        self.assertEqual(counts, {"memories":1,"memory_proposals":1,"profiles":2,"feedback":1,"backup_path":None})
        row = conn.execute("SELECT * FROM memories").fetchone()
        self.assertTrue(row["value"].startswith("nxenc1:"))
        self.assertNotEqual(row["value_key"], "peanuts")
        self.assertEqual(vault.decrypt(row["value"], owner_id="u1", table="memories",
                                       row_id="m1", field="value", keyring=self.ring), "Peanuts")
        self.assertIsNone(conn.execute("SELECT age_group FROM profiles").fetchone()[0])
        self.assertEqual(vault.migrate_plaintext(conn, self.ring),
                         {"memories":0,"memory_proposals":0,"profiles":0,"feedback":0,"backup_path":None})
        self.assertEqual(conn.execute("SELECT version FROM schema_versions").fetchone()[0], 4)
        conn.close()


    def test_key_rotation_reencrypts_rows(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript("""
        CREATE TABLE memories(id TEXT,user_id TEXT,value TEXT,value_key TEXT);
        CREATE TABLE memory_proposals(id TEXT,user_id TEXT,value TEXT,value_key TEXT);
        CREATE TABLE profiles(user_id TEXT,display_name TEXT,display_name_enc TEXT,age_group TEXT,age_group_enc TEXT);
        CREATE TABLE schema_versions(version INTEGER PRIMARY KEY, applied_at REAL);
        CREATE TABLE feedback(id TEXT,user_id TEXT,doctor_comment TEXT);
        INSERT INTO memories VALUES('m1','u1','Peanuts','peanuts');
        """)
        vault.migrate_plaintext(conn, self.ring)
        conn.execute("INSERT INTO feedback VALUES(?,?,?)", ("f1","u1",
            vault.encrypt("clinician comment", owner_id="u1", table="feedback", row_id="f1",
                          field="doctor_comment", keyring=self.ring)))
        conn.commit()
        new = vault.make_rotated_keyring(self.ring)
        vault.rotate_keyring(conn, self.ring, new)
        row = conn.execute("SELECT * FROM memories").fetchone()
        self.assertEqual(vault.decrypt(row["value"], owner_id="u1", table="memories",
                                       row_id="m1", field="value", keyring=new), "Peanuts")
        self.assertEqual(row["value_key"], vault.blind_index("peanuts", keyring=new))
        frow = conn.execute("SELECT * FROM feedback").fetchone()
        self.assertEqual(vault.decrypt(frow["doctor_comment"], owner_id="u1", table="feedback",
                                       row_id="f1", field="doctor_comment", keyring=new), "clinician comment")
        conn.close()

    def test_encrypted_backup_and_restore(self):
        import tempfile
        from pathlib import Path
        source = sqlite3.connect(":memory:")
        source.execute("CREATE TABLE demo(value TEXT)")
        source.execute("INSERT INTO demo VALUES('safe')")
        source.commit()
        with tempfile.TemporaryDirectory() as d:
            backup = Path(d) / "backup.nxb"
            restored = Path(d) / "restored.sqlite"
            vault.encrypted_backup(source, backup, self.ring)
            self.assertTrue(backup.read_bytes().startswith(b"NXB1"))
            vault.restore_backup(backup, restored, self.ring)
            check = sqlite3.connect(restored)
            self.assertEqual(check.execute("SELECT value FROM demo").fetchone()[0], "safe")
            check.close()
            with self.assertRaises(vault.VaultError):
                vault.restore_backup(backup, Path(d) / "bad.sqlite", vault.generate_keyring())
        source.close()


    def test_disk_migration_creates_encrypted_prechange_backup(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            db_path = Path(d) / "old.sqlite"
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            conn.executescript("""
            CREATE TABLE memories(id TEXT,user_id TEXT,value TEXT,value_key TEXT);
            CREATE TABLE memory_proposals(id TEXT,user_id TEXT,value TEXT,value_key TEXT);
            CREATE TABLE profiles(user_id TEXT,display_name TEXT,age_group TEXT);
            CREATE TABLE schema_versions(version INTEGER PRIMARY KEY, applied_at REAL);
            INSERT INTO memories VALUES('m1','u1','legacy allergy','legacy allergy');
            INSERT INTO profiles VALUES('u1','Alice','18_29');
            """)
            result = vault.migrate_plaintext(conn, self.ring)
            self.assertTrue(result["backup_path"])
            backup = Path(result["backup_path"])
            self.assertTrue(backup.exists())
            self.assertTrue(backup.read_bytes().startswith(b"NXB1"))
            restored = Path(d) / "pre-migration.sqlite"
            vault.restore_backup(backup, restored, self.ring)
            old = sqlite3.connect(restored)
            self.assertEqual(old.execute("SELECT value FROM memories").fetchone()[0], "legacy allergy")
            self.assertEqual(old.execute("SELECT display_name FROM profiles").fetchone()[0], "Alice")
            old.close()
            encrypted = conn.execute("SELECT value FROM memories").fetchone()[0]
            self.assertTrue(encrypted.startswith("nxenc1:"))
            conn.close()


if __name__ == "__main__":
    unittest.main()
