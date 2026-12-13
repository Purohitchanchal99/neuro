import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import download_public_data as dl


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.headers = {"Content-Length": str(len(payload))}
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def raise_for_status(self): pass
    def iter_content(self, chunk_size=1024):
        yield self.payload


class FakeSession:
    def __init__(self, payload): self.payload = payload; self.url = None
    def get(self, url, **kwargs): self.url = url; return FakeResponse(self.payload)


def zip_bytes(name="foods.csv", content=b"fdcId,description\n1,Test food\n"):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(name, content)
    return stream.getvalue()


class PublicDataDownloadTests(unittest.TestCase):
    def test_downloads_only_explicitly_cleared_dataset(self):
        with self.assertRaisesRegex(dl.DownloadError, "not cleared"):
            dl.download_resource("us-openstax-anatomy-physiology-2e", session=FakeSession(zip_bytes()))

    def test_rejects_non_allowlisted_hosts(self):
        with self.assertRaisesRegex(dl.DownloadError, "allow-list"):
            dl._validate_url("https://example.com/data.zip")

    def test_extracts_rights_cleared_food_dataset_and_writes_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            session = FakeSession(zip_bytes())
            with patch.object(dl, "DOWNLOAD_DIR", Path(tmp)):
                result = dl.download_resource("usda-fooddata-central-foundation-foods-2026-10", session=session)
                out = Path(tmp) / "usda-fooddata-central-foundation-foods-2026-10"
                self.assertTrue((out / "extracted" / "foods.csv").is_file())
                self.assertTrue((out / "download_manifest.json").is_file())
                self.assertEqual(result["extracted_files"], ["foods.csv"])
                self.assertEqual(result["licence"], "CC0 1.0 Universal; public domain")

    def test_zip_path_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "bad.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("../escape.txt", "bad")
            with self.assertRaisesRegex(dl.DownloadError, "unsafe path"):
                dl._safe_extract(archive, Path(tmp) / "out")


if __name__ == "__main__":
    unittest.main()
