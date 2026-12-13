import hashlib
import io
import json
import unittest
from urllib.parse import urlencode

from neuronox_knowledge import api, catalog as cat, registry
from neuronox_knowledge.api import build_openapi, create_app, ROUTES
from neuronox_knowledge.cli import main as cli_main
from neuronox_knowledge.downloader import Downloader
from neuronox_knowledge.ingest import ingest_source
from neuronox_knowledge.jsonschema_lite import validate
from neuronox_knowledge.library import KnowledgeLibrary
from neuronox_knowledge.schemas_gen import (ALL_SCHEMAS, error_schema, page_schema, search_response_schema,
                                            source_public_schema)

from helpers import REPO, Env, FakeServer, fixture_entry, make_pdf

PAGES = ["Cardiology chapter\nHypertension is persistently raised blood pressure.",
         "Drug section\nBeta blockers reduce heart rate in hypertension.",
         "Renal chapter\nChronic kidney disease staging by eGFR."]
OUTLINE = [(0, "Cardiology", 0), (1, "Drugs", 1), (0, "Renal", 2)]
REVIEW = dict(clinical_review_status="reviewed", clinical_reviewer="Dr Test", clinical_review_date="2026-02-01")


class Fixture:
    """Env with two ingested books; callers choose which are reviewed/approved."""

    def __init__(self, approve=(), review=()):
        self.pdf = make_pdf(PAGES, OUTLINE)
        self.srv = FakeServer({"/a.pdf": [(200, self.pdf, "application/pdf")],
                               "/b.pdf": [(200, make_pdf(["Eye chapter\nGlaucoma raises intraocular pressure."]), "application/pdf")]})
        self.srv.__enter__()
        entries = []
        for sid, prof, path, fname in (("test-a", "general_physician", "/a.pdf", "a.pdf"),
                                       ("test-b", "ophthalmologist", "/b.pdf", "b.pdf")):
            e = fixture_entry(source_id=sid, profession=prof, download_url=self.srv.url(path), filename=fname,
                              specialty="ophthalmology" if prof == "ophthalmologist" else "general_medicine")
            if sid in review:
                e.update(REVIEW)
            if sid in approve:
                e.update(REVIEW, approved_for_retrieval=True)
            entries.append(e)
        self.env = Env(entries)
        self.env.sync()
        dl = Downloader(self.env.settings, self.env.conn, allow_http=True, sleep=lambda s: None)
        for sid in ("test-a", "test-b"):
            assert dl.download(sid).status == "downloaded"
            ingest_source(self.env.settings, self.env.conn, sid)
        self.lib = KnowledgeLibrary(self.env.conn, self.env.settings)

    def close(self):
        self.srv.__exit__()
        self.env.close()


def call(app, path, query=None, method="GET"):
    out = {}
    environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": urlencode(query or {})}

    def start(status, headers):
        out["status"], out["headers"] = status, dict(headers)

    body = b"".join(app(environ, start))
    return out["status"], json.loads(body), out["headers"]


class RetrievalGating(unittest.TestCase):
    def test_nothing_retrievable_by_default(self):
        f = Fixture()
        try:
            self.assertEqual(f.lib.search("hypertension")["total_matches"], 0)
            self.assertEqual(f.lib.list_sources(), [])
            self.assertEqual(f.lib.stats()["sources_retrievable"], 0)
            self.assertEqual(f.lib.stats()["sources_catalogued"], 2)
            self.assertGreater(f.env.conn.execute("SELECT COUNT(*) FROM pages").fetchone()[0], 0)
        finally:
            f.close()

    def test_reviewed_but_not_approved_is_still_invisible(self):
        f = Fixture(review=("test-a",))
        try:
            self.assertEqual(f.lib.search("hypertension")["total_matches"], 0)
        finally:
            f.close()

    def test_approved_source_is_retrievable_with_page_citation(self):
        f = Fixture(approve=("test-a",))
        try:
            res = f.lib.search("hypertension")
            self.assertEqual(res["total_matches"], 2)
            self.assertEqual({h["citation"]["source_id"] for h in res["results"]}, {"test-a"})
            hit = res["results"][0]["citation"]
            for key in ("page_number", "chapter", "licence", "licence_url", "checksum_sha256", "attribution_text"):
                self.assertIn(key, hit)
            self.assertEqual(hit["review_status"], {"source_verified": True, "licence_verified": True,
                                                    "clinical_review_status": "reviewed", "approved_for_retrieval": True})
            self.assertEqual(validate(res, search_response_schema()), [])
            by_page = {h["citation"]["page_number"]: h["citation"] for h in res["results"]}
            self.assertEqual(by_page[2]["section"], "Drugs")
            self.assertEqual(by_page[2]["chapter"], "Cardiology")
        finally:
            f.close()

    def test_unapproved_sibling_never_leaks(self):
        f = Fixture(approve=("test-a",))
        try:
            self.assertEqual(f.lib.search("glaucoma")["total_matches"], 0)
            with self.assertRaises(Exception):
                f.lib.get_source("test-b")
            with self.assertRaises(Exception):
                f.lib.get_page("test-b", 1)
        finally:
            f.close()

    def test_filters_and_profession_axes(self):
        f = Fixture(approve=("test-a", "test-b"))
        try:
            self.assertEqual(f.lib.search("pressure", profession="ophthalmologist")["total_matches"], 1)
            self.assertEqual(f.lib.search("pressure", classification="general_medicine")["total_matches"], 1)
            self.assertEqual(f.lib.search("pressure", classification="ophthalmology")["results"][0]["citation"]["source_id"], "test-b")
            self.assertEqual(f.lib.search("pressure", country="India")["total_matches"], 0)
            with self.assertRaises(ValueError):
                f.lib.search("pressure", bogus="x")
        finally:
            f.close()

    def test_query_is_injection_safe_and_validated(self):
        f = Fixture(approve=("test-a",))
        try:
            f.lib.search('hypertension" OR 1=1 --')  # must not raise
            with self.assertRaises(ValueError):
                f.lib.search("   ")
        finally:
            f.close()

    def test_revoking_licence_hides_content(self):
        f = Fixture(approve=("test-a",))
        try:
            self.assertEqual(f.lib.search("hypertension")["total_matches"], 2)
            f.env.conn.execute("UPDATE sources SET approved_for_retrieval=0 WHERE source_id='test-a'")
            self.assertEqual(f.lib.search("hypertension")["total_matches"], 0)
        finally:
            f.close()


class RestApi(unittest.TestCase):
    def setUp(self):
        self.f = Fixture(approve=("test-a",))
        self.app = create_app(self.f.lib)

    def tearDown(self):
        self.f.close()

    def test_health_and_taxonomy(self):
        st, body, _ = call(self.app, "/v1/health")
        self.assertEqual((st, body["sources_retrievable"]), ("200 OK", 1))
        st, body, _ = call(self.app, "/v1/taxonomy")
        self.assertIn("ophthalmology", {p["classification"] for p in body["professions"]})

    def test_search_endpoint_schema_valid(self):
        st, body, hdr = call(self.app, "/v1/search", {"q": "hypertension", "profession": "general_physician", "limit": 1})
        self.assertEqual(st, "200 OK")
        self.assertEqual(len(body["results"]), 1)
        self.assertEqual(body["total_matches"], 2)
        self.assertEqual(validate(body, search_response_schema()), [])
        self.assertIn("application/json", hdr["Content-Type"])

    def test_sources_and_pages(self):
        st, body, _ = call(self.app, "/v1/sources")
        self.assertEqual([s["source_id"] for s in body["sources"]], ["test-a"])
        self.assertEqual(validate(body["sources"][0], source_public_schema()), [])
        st, body, _ = call(self.app, "/v1/sources/test-a")
        self.assertEqual(body["access_class"], "reusable")
        st, body, _ = call(self.app, "/v1/sources/test-a/pages/2")
        self.assertIn("Beta blockers", body["text"])
        self.assertEqual(validate(body, page_schema()), [])

    def test_unapproved_and_unknown_are_identical_404(self):
        a = call(self.app, "/v1/sources/test-b")
        b = call(self.app, "/v1/sources/does-not-exist")
        self.assertEqual(a[0], "404 Not Found")
        self.assertEqual(a[1]["error"]["code"], b[1]["error"]["code"])
        self.assertEqual(call(self.app, "/v1/sources/test-b/pages/1")[0], "404 Not Found")
        self.assertEqual(call(self.app, "/v1/sources/test-a/pages/99")[0], "404 Not Found")
        self.assertEqual(validate(a[1], error_schema()), [])

    def test_bad_requests(self):
        self.assertEqual(call(self.app, "/v1/search")[0], "400 Bad Request")
        self.assertEqual(call(self.app, "/v1/search", {"q": "x", "limit": "abc"})[0], "400 Bad Request")
        self.assertEqual(call(self.app, "/v1/search", {"q": "x", "country": "India"})[1]["total_matches"], 0)

    def test_read_only(self):
        for m in ("POST", "PUT", "DELETE", "PATCH"):
            self.assertEqual(call(self.app, "/v1/search", method=m)[0], "405 Method Not Allowed")
        self.assertEqual(call(self.app, "/nope")[0], "404 Not Found")

    def test_openapi_covers_every_route(self):
        spec = call(self.app, "/v1/openapi.json")[1]
        self.assertEqual(len(spec["paths"]), len(ROUTES))
        self.assertIn("/v1/sources/{source_id}/pages/{page_no}", spec["paths"])


class SchemaFiles(unittest.TestCase):
    def test_published_schema_files_match_generator(self):
        for name, fn in ALL_SCHEMAS.items():
            on_disk = json.loads((REPO / "schemas" / name).read_text(encoding="utf-8"))
            self.assertEqual(on_disk, fn(), f"schemas/{name} is stale; run `neuronox-kb schemas`")


class CliEndToEnd(unittest.TestCase):
    """Full human workflow through the CLI against a local server (synthetic fixture, offline)."""

    def run_cli(self, home, *args):
        import contextlib
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main(["--home", str(home), *args])
        return code, out.getvalue(), err.getvalue()

    def test_workflow(self):
        pdf = make_pdf(PAGES, OUTLINE)
        with FakeServer({"/a.pdf": [(200, pdf, "application/pdf")]}) as srv:
            base = fixture_entry(source_id="test-cli", permission_status="UNASSESSED", licence_verified=False,
                                 licence_verified_by=None, verification_date=None, licence_notes=None,
                                 licence_snapshot_sha256=None, commercial_use_allowed=None, AI_ingestion_allowed=None,
                                 redistribution_allowed=None, attribution_required=None, source_verified=False,
                                 source_verified_by=None, download_url=None, licence_url=None, licence="unknown")
            env = Env([base])
            home = env.settings.home
            try:
                self.assertEqual(self.run_cli(home, "validate")[0], 0)
                self.assertEqual(self.run_cli(home, "init")[0], 0)
                code, out, _ = self.run_cli(home, "download")
                self.assertIn("nothing eligible", out)
                (home / "licence.html").write_text("<html>CC BY 4.0 licence page (test)</html>")
                # licence verify without evidence is refused
                code, _, err = self.run_cli(home, "licence-verify", "test-cli", "--tier", "B", "--licence-name", "CC BY 4.0",
                                            "--licence-url", "https://example.test/l", "--verified-by", "T",
                                            "--notes", "checked the licence page text for AI use", "--commercial", "yes",
                                            "--ai", "yes", "--redistribution", "yes", "--attribution", "yes")
                self.assertEqual(code, 2)
                code, out, err = self.run_cli(home, "licence-verify", "test-cli", "--tier", "B", "--licence-name", "CC BY 4.0",
                                              "--licence-url", "https://example.test/l", "--verified-by", "T",
                                              "--notes", "checked the licence page text for AI use", "--commercial", "yes",
                                              "--ai", "yes", "--redistribution", "yes", "--attribution", "yes",
                                              "--snapshot-file", str(home / "licence.html"), "--download-url", srv.url("/a.pdf"))
                self.assertEqual(code, 0, err)
                # still blocked: source not verified yet
                code, out, _ = self.run_cli(home, "list", "--why")
                self.assertIn("source not verified", out)
                self.assertEqual(self.run_cli(home, "source-verify", "test-cli", "--by", "T")[0], 0)
                code, out, _ = self.run_cli(home, "list", "--eligible")
                self.assertIn("ELIGIBLE", out)
                # approve before download/ingest/review is refused
                self.assertEqual(self.run_cli(home, "approve", "test-cli")[0], 2)
                # real downloader would refuse http; use the library with allow_http for the local server
                conn = env.conn
                env.sync()
                dl = Downloader(env.settings, conn, allow_http=True, sleep=lambda s: None)
                self.assertEqual(dl.download("test-cli").status, "downloaded")
                self.assertEqual(self.run_cli(home, "verify-checksums")[0], 0)
                self.assertEqual(self.run_cli(home, "ingest")[0], 0)
                self.assertEqual(self.run_cli(home, "approve", "test-cli")[0], 2)  # no clinical review yet
                self.assertEqual(self.run_cli(home, "review", "test-cli", "--status", "reviewed", "--reviewer", "Dr T")[0], 0)
                self.assertEqual(self.run_cli(home, "approve", "test-cli")[0], 0)
                code, out, _ = self.run_cli(home, "search", "hypertension")
                self.assertIn('"page_number"', out)
                self.assertEqual(self.run_cli(home, "revoke", "test-cli")[0], 0)
                code, out, _ = self.run_cli(home, "search", "hypertension")
                self.assertIn('"total_matches": 0', out)
                self.assertEqual(self.run_cli(home, "reports")[0], 0)
                self.assertTrue((home / "docs" / "LICENCE_AUDIT_REPORT.md").exists())
            finally:
                env.close()

    def test_review_downgrade_revokes_approval(self):
        env = Env([fixture_entry(**REVIEW, approved_for_retrieval=True)])
        try:
            code, _, _ = self.run_cli(env.settings.home, "review", "test-verified-book", "--status", "in_review", "--reviewer", "Dr T")
            self.assertEqual(code, 0)
            _, entries = cat.load_validated(env.settings.catalog_path)
            self.assertFalse(entries[0]["approved_for_retrieval"])
        finally:
            env.close()


if __name__ == "__main__":
    unittest.main()
