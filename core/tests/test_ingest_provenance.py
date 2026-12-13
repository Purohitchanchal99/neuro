import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ingest


class IngestProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.source = self.root / "guide.txt"
        self.source.write_text("A sufficiently long clinician reviewed knowledge passage. " * 8, encoding="utf-8")
        self.digest = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.meta = {"source_id": "src-1", "title": "Guideline title", "publisher": "Publisher",
                     "jurisdiction": "India", "specialty": "nutrition", "edition": "2026",
                     "licence_name": "CC BY 4.0", "reviewer": "Dr Reviewer", "review_date": "2026-12-10",
                     "version": 2, "sha256": self.digest}

    def tearDown(self):
        self.tmp.cleanup()

    def test_chunk_retains_full_provenance_and_page_reference(self):
        with patch.object(ingest, "read_pages", return_value=[("p7", "A sufficiently long clinician reviewed knowledge passage. " * 8)]):
            items = ingest.build_items({"guide.txt": self.meta}, self.root)
        self.assertTrue(items)
        item = items[0]
        self.assertEqual(item["source"], "guide.txt (p7)")
        self.assertEqual(item["source_id"], "src-1")
        self.assertEqual(item["jurisdiction"], "India")
        self.assertEqual(item["reviewer"], "Dr Reviewer")
        self.assertEqual(item["source_version"], 2)

    def test_changed_file_is_skipped(self):
        self.source.write_text("A changed document that no longer matches its approved fingerprint. " * 8, encoding="utf-8")
        with patch.object(ingest, "read_pages") as reader:
            items = ingest.build_items({"guide.txt": self.meta}, self.root)
        self.assertEqual(items, [])
        reader.assert_not_called()

    def test_page_missing_is_retained_as_empty_page(self):
        with patch.object(ingest, "read_pages", return_value=[("", "A sufficiently long clinician reviewed knowledge passage. " * 8)]):
            items = ingest.build_items({"guide.txt": self.meta}, self.root)
        self.assertEqual(items[0]["page"], "")
        self.assertEqual(items[0]["source"], "guide.txt")


if __name__ == "__main__":
    unittest.main()
