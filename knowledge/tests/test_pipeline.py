import hashlib
import json
import unittest

from neuronox_knowledge import registry
from neuronox_knowledge.downloader import Downloader, verify_all
from neuronox_knowledge.errors import IngestionError, PolicyViolation
from neuronox_knowledge.extract import extract_document
from neuronox_knowledge.ingest import ingest_all, ingest_source

from helpers import Env, FakeServer, fixture_entry, make_pdf

PAGES = ["Chapter one introduction\nHypertension is persistently raised blood pressure.",
         "Section on drugs\nBeta blockers reduce heart rate.",
         "Chapter two renal\nChronic kidney disease staging by eGFR."]
OUTLINE = [(0, "Cardiology", 0), (1, "Drugs", 1), (0, "Renal", 2)]


class Extraction(unittest.TestCase):
    def test_pdf_preserves_pages_chapters_sections(self):
        import tempfile, pathlib
        p = pathlib.Path(tempfile.mkdtemp()) / "x.pdf"
        p.write_bytes(make_pdf(PAGES, OUTLINE))
        recs = extract_document(p)
        self.assertEqual([r.page_no for r in recs], [1, 2, 3])
        self.assertEqual(recs[0].chapter, "Cardiology")
        self.assertEqual(recs[1].chapter, "Cardiology")
        self.assertEqual(recs[1].section, "Drugs")
        self.assertEqual(recs[2].chapter, "Renal")
        self.assertIn("Hypertension", recs[0].text)

    def test_markdown_headings(self):
        import tempfile, pathlib
        p = pathlib.Path(tempfile.mkdtemp()) / "x.md"
        p.write_text("# Ch1\ntext\n## Sec A\nmore")
        recs = extract_document(p)
        self.assertEqual((recs[0].chapter, recs[0].section), ("Ch1", "Sec A"))

    def test_unsupported_type(self):
        import tempfile, pathlib
        p = pathlib.Path(tempfile.mkdtemp()) / "x.docx"
        p.write_bytes(b"x")
        with self.assertRaises(IngestionError):
            extract_document(p)


class DownloadAndIngest(unittest.TestCase):
    def setUp(self):
        self.pdf = make_pdf(PAGES, OUTLINE)
        self.digest = hashlib.sha256(self.pdf).hexdigest()

    def _env(self, server, path="/book.pdf", **over):
        e = fixture_entry(download_url=server.url(path), **over)
        env = Env([e])
        env.sync()
        return env

    def _dl(self, env, **kw):
        kw.setdefault("sleep", lambda s: None)
        return Downloader(env.settings, env.conn, allow_http=True, **kw)

    def test_happy_path_download_hash_provenance_ingest(self):
        with FakeServer({"/book.pdf": [(200, self.pdf, "application/pdf")]}) as srv:
            env = self._env(srv)
            try:
                out = self._dl(env).download("test-verified-book")
                self.assertEqual(out.status, "downloaded")
                src = registry.get_source(env.conn, "test-verified-book")
                self.assertEqual(src["checksum_sha256"], self.digest)
                f = env.settings.home / src["file_path"]
                self.assertTrue(f.exists())
                prov = json.loads((f.parent / "book.pdf.provenance.json").read_text())
                self.assertEqual(prov["licence"], "CC BY 4.0")
                self.assertEqual(prov["checksum_sha256"], self.digest)
                self.assertEqual(ingest_source(env.settings, env.conn, "test-verified-book").status, "ingested")
                self.assertEqual(registry.get_source(env.conn, "test-verified-book")["page_count"], 3)
                self.assertEqual(verify_all(env.settings, env.conn)[0][1], "ok")
            finally:
                env.close()

    def test_unverified_source_is_never_fetched(self):
        with FakeServer({"/book.pdf": [(200, self.pdf, "application/pdf")]}) as srv:
            env = self._env(srv, permission_status="UNASSESSED", licence_verified=False,
                            commercial_use_allowed=None, AI_ingestion_allowed=None, source_verified=False,
                            source_verified_by=None)
            try:
                out = self._dl(env).download("test-verified-book")
                self.assertEqual(out.status, "blocked_policy")
                self.assertEqual(srv.hits.get("/book.pdf", 0), 0, "server must not even be contacted")
            finally:
                env.close()

    def test_download_all_eligible_skips_blocked(self):
        with FakeServer({"/book.pdf": [(200, self.pdf, "application/pdf")]}) as srv:
            env = Env([fixture_entry(download_url=srv.url("/book.pdf")),
                       fixture_entry(source_id="test-blocked", permission_status="C", licence_verified=False,
                                     commercial_use_allowed=None, AI_ingestion_allowed=None,
                                     download_url=srv.url("/blocked.pdf"))])
            env.sync()
            try:
                outcomes, blocked = self._dl(env).download_all_eligible()
                self.assertEqual([o.source_id for o in outcomes], ["test-verified-book"])
                self.assertIn("test-blocked", blocked)
                self.assertNotIn("/blocked.pdf", srv.hits)
            finally:
                env.close()

    def test_retry_on_503_then_success(self):
        with FakeServer({"/book.pdf": [(503, b"no", "text/plain"), (503, b"no", "text/plain"),
                                       (200, self.pdf, "application/pdf")]}) as srv:
            env = self._env(srv)
            try:
                sleeps = []
                out = self._dl(env, sleep=sleeps.append).download("test-verified-book")
                self.assertEqual(out.status, "downloaded")
                self.assertEqual(srv.hits["/book.pdf"], 3)
                self.assertEqual(sleeps, [1.0, 2.0])
                n = env.conn.execute("SELECT COUNT(*) FROM download_log WHERE outcome='retry'").fetchone()[0]
                self.assertEqual(n, 2)
            finally:
                env.close()

    def test_404_is_not_retried(self):
        with FakeServer({}) as srv:
            env = self._env(srv)
            try:
                out = self._dl(env).download("test-verified-book")
                self.assertEqual(out.status, "failed")
                self.assertEqual(srv.hits["/book.pdf"], 1)
                self.assertIsNotNone(registry.get_source(env.conn, "test-verified-book")["last_error"])
            finally:
                env.close()

    def test_gives_up_after_max_attempts(self):
        with FakeServer({"/book.pdf": [(500, b"x", "text/plain")]}) as srv:
            env = self._env(srv)
            try:
                out = self._dl(env, max_attempts=3).download("test-verified-book")
                self.assertEqual(out.status, "failed")
                self.assertEqual(srv.hits["/book.pdf"], 3)
            finally:
                env.close()

    def test_html_paywall_page_rejected_and_not_stored(self):
        with FakeServer({"/book.pdf": [(200, b"<html>please log in</html>", "text/html")]}) as srv:
            env = self._env(srv)
            try:
                out = self._dl(env).download("test-verified-book")
                self.assertEqual(out.status, "invalid_file")
                self.assertEqual(list(env.settings.knowledge_root.rglob("*.pdf*")), [])
            finally:
                env.close()

    def test_pinned_checksum_mismatch(self):
        with FakeServer({"/book.pdf": [(200, self.pdf, "application/pdf")]}) as srv:
            env = self._env(srv, expected_checksum_sha256="0" * 64)
            try:
                self.assertEqual(self._dl(env).download("test-verified-book").status, "checksum_mismatch")
                self.assertEqual(list(env.settings.knowledge_root.rglob("*.pdf*")), [])
            finally:
                env.close()

    def test_pinned_checksum_match(self):
        with FakeServer({"/book.pdf": [(200, self.pdf, "application/pdf")]}) as srv:
            env = self._env(srv, expected_checksum_sha256=self.digest)
            try:
                self.assertEqual(self._dl(env).download("test-verified-book").status, "downloaded")
            finally:
                env.close()

    def test_never_silently_overwrites(self):
        with FakeServer({"/book.pdf": [(200, self.pdf, "application/pdf")]}) as srv:
            env = self._env(srv)
            try:
                dl = self._dl(env)
                self.assertEqual(dl.download("test-verified-book").status, "downloaded")
                self.assertEqual(dl.download("test-verified-book").status, "skipped_existing")
                self.assertEqual(srv.hits["/book.pdf"], 1, "second run must not refetch")
                src = registry.get_source(env.conn, "test-verified-book")
                target = env.settings.home / src["file_path"]
                target.write_bytes(b"%PDF-tampered")
                out = dl.download("test-verified-book")
                self.assertEqual(out.status, "refused_overwrite")
                self.assertEqual(target.read_bytes(), b"%PDF-tampered")
            finally:
                env.close()

    def test_duplicate_documents_detected(self):
        with FakeServer({"/a.pdf": [(200, self.pdf, "application/pdf")],
                         "/b.pdf": [(200, self.pdf, "application/pdf")]}) as srv:
            env = Env([fixture_entry(source_id="test-a", download_url=srv.url("/a.pdf")),
                       fixture_entry(source_id="test-b", download_url=srv.url("/b.pdf"), filename="b.pdf")])
            env.sync()
            try:
                dl = self._dl(env)
                self.assertEqual(dl.download("test-a").status, "downloaded")
                out = dl.download("test-b")
                self.assertEqual(out.status, "duplicate")
                self.assertEqual(registry.get_source(env.conn, "test-b")["duplicate_of"], "test-a")
                self.assertEqual(list(env.settings.knowledge_root.rglob("b.pdf*")), [])
            finally:
                env.close()

    def test_incremental_ingestion(self):
        with FakeServer({"/book.pdf": [(200, self.pdf, "application/pdf")]}) as srv:
            env = self._env(srv)
            try:
                self._dl(env).download("test-verified-book")
                self.assertEqual(ingest_source(env.settings, env.conn, "test-verified-book").status, "ingested")
                self.assertEqual(ingest_source(env.settings, env.conn, "test-verified-book").status, "skipped")
                self.assertEqual(ingest_source(env.settings, env.conn, "test-verified-book", reingest=True).status, "ingested")
                n = env.conn.execute("SELECT COUNT(*) FROM pages").fetchone()[0]
                self.assertEqual(n, 3, "re-ingest must replace, not duplicate, pages")
                self.assertEqual([o.status for o in ingest_all(env.settings, env.conn)], ["skipped"])
            finally:
                env.close()

    def test_ingest_refuses_ineligible_source(self):
        env = Env([fixture_entry(permission_status="C", licence_verified=False, commercial_use_allowed=None,
                                 AI_ingestion_allowed=None)])
        env.sync()
        try:
            with self.assertRaises(PolicyViolation):
                ingest_source(env.settings, env.conn, "test-verified-book")
        finally:
            env.close()

    def test_ingest_detects_tampering(self):
        with FakeServer({"/book.pdf": [(200, self.pdf, "application/pdf")]}) as srv:
            env = self._env(srv)
            try:
                self._dl(env).download("test-verified-book")
                f = env.settings.home / registry.get_source(env.conn, "test-verified-book")["file_path"]
                f.write_bytes(self.pdf + b"\n%tamper")
                with self.assertRaises(IngestionError):
                    ingest_source(env.settings, env.conn, "test-verified-book")
                self.assertEqual(verify_all(env.settings, env.conn)[0][1], "mismatch")
            finally:
                env.close()


if __name__ == "__main__":
    unittest.main()
