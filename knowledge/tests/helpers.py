import hashlib
import http.server
import io
import json
import shutil
import tempfile
import threading
from pathlib import Path

from neuronox_knowledge import catalog as cat
from neuronox_knowledge import db as dbm
from neuronox_knowledge import registry
from neuronox_knowledge.config import Settings

REPO = Path(__file__).resolve().parent.parent
FIXTURE_NOTE = "TEST FIXTURE: synthetic data created by the test-suite, not a real source or licence."


def make_pdf(pages, outline=None):
    """pages: list[str]; outline: list[(level, title, page_index)]. Requires reportlab (dev dependency)."""
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    marks = {}
    for i, text in enumerate(pages):
        for level, title, pg in (outline or []):
            if pg == i:
                key = f"bm{level}_{i}"
                c.bookmarkPage(key)
                c.addOutlineEntry(title, key, level=level)
        y = 800
        for line in text.split("\n"):
            c.drawString(60, y, line)
            y -= 18
        c.showPage()
    c.save()
    return buf.getvalue()


def fixture_entry(sid="test-verified-book", **over):
    e = dict(
        source_id=sid, country="USA", profession="general_physician", title="Synthetic Test Book",
        resource_type="textbook", language="en", specialty="general_medicine", subject="Cardiology basics",
        author="Test Author", publisher="Test Publisher", edition="1", publication_year=2024,
        source_url="https://example.test/book", download_url="http://127.0.0.1:0/book.pdf", filename="book.pdf",
        licence="CC BY 4.0", licence_url="https://example.test/licence", free_to_read=True,
        commercial_use_allowed=True, AI_ingestion_allowed=True, redistribution_allowed=True,
        attribution_required=True, attribution_text="Synthetic Test Book, Test Author, CC BY 4.0",
        permission_status="B", licence_verified=True, licence_verified_by="tester", verification_date="2026-01-01",
        licence_notes="Synthetic verification notes for the automated tests only.",
        licence_snapshot_sha256=hashlib.sha256(b"licence page").hexdigest(),
        source_verified=True, source_verified_by="tester", catalog_notes=FIXTURE_NOTE,
    )
    e.update(over)
    return e


class Env:
    """Temporary repository home with catalog + DB."""

    def __init__(self, entries):
        self.tmp = Path(tempfile.mkdtemp(prefix="nkb-test-"))
        for d in ("catalog", "data", "knowledge", "docs"):
            (self.tmp / d).mkdir()
        self.settings = Settings(home=self.tmp)
        self.set_catalog(entries)
        self.conn = dbm.connect(self.settings.db_path)

    def set_catalog(self, entries):
        env = {"schema_version": "1.0", "description": "test", "sources": []}
        cat.save_envelope(self.settings.catalog_path, env, entries)

    def sync(self):
        _, entries = cat.load_validated(self.settings.catalog_path)
        return registry.sync_catalog(self.conn, entries)

    def close(self):
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)


class FakeServer:
    """Local HTTP server. routes: path -> list of (status, body_bytes, content_type) served in sequence."""

    def __init__(self, routes):
        self.routes, self.hits = routes, {}
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seq = outer.routes.get(self.path)
                n = outer.hits.get(self.path, 0)
                outer.hits[self.path] = n + 1
                if not seq:
                    self.send_response(404); self.end_headers(); return
                status, body, ctype = seq[min(n, len(seq) - 1)]
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()

    def url(self, path):
        return f"http://127.0.0.1:{self.httpd.server_address[1]}{path}"
