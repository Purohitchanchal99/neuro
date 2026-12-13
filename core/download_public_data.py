"""Download explicitly rights-cleared datasets from Neuronox's source catalogue.

This downloader is deliberately narrow: it downloads only catalogue entries with
explicit commercial and AI-ingestion clearance, only HTTPS URLs on allow-listed
hosts, and never fetches books whose permissions are unknown or require consent.
"""
from __future__ import annotations
import argparse
import json
import os
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse
import requests
from source_catalog import load_catalog, list_resources

ROOT = Path(__file__).resolve().parent
DOWNLOAD_DIR = ROOT / "knowledge" / "downloads"
ALLOWED_HOSTS = {"fdc.nal.usda.gov"}
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 1024 * 1024 * 1024


class DownloadError(RuntimeError):
    pass


def find_resource(resource_id: str) -> dict:
    for item in list_resources(load_catalog()):
        if item["id"] == resource_id:
            return item
    raise DownloadError("Unknown resource ID.")


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise DownloadError("Download URL is not on the HTTPS allow-list.")


def _safe_extract(archive: Path, destination: Path) -> list[str]:
    extracted = []
    total = 0
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = info.filename
            posix = PurePosixPath(name)
            if posix.is_absolute() or ".." in posix.parts or not name:
                raise DownloadError("Archive contains an unsafe path.")
            mode = info.external_attr >> 16
            if mode & 0o170000 == 0o120000:
                raise DownloadError("Archive contains a symbolic link.")
            total += info.file_size
            if total > MAX_UNCOMPRESSED_BYTES:
                raise DownloadError("Archive exceeds the uncompressed size limit.")
            if info.compress_size and info.file_size / info.compress_size > 200:
                raise DownloadError("Archive contains a suspicious compression ratio.")
        for info in zf.infolist():
            target = (destination / info.filename).resolve()
            if destination.resolve() not in target.parents and target != destination.resolve():
                raise DownloadError("Archive extraction escaped its destination.")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("wb") as dst:
                while True:
                    block = src.read(1024 * 1024)
                    if not block:
                        break
                    dst.write(block)
            extracted.append(str(target.relative_to(destination)))
    return extracted


def download_resource(resource_id: str, *, session=requests) -> dict:
    item = find_resource(resource_id)
    if item.get("ai_ingestion_permission") != "granted" or item.get("commercial_use") != "granted":
        raise DownloadError("Blocked: exact resource is not cleared for commercial AI ingestion.")
    url = item.get("download_url")
    if not url:
        raise DownloadError("No direct download URL is registered for this resource.")
    _validate_url(url)
    target_dir = DOWNLOAD_DIR / resource_id
    target_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".download-", suffix=".zip", dir=target_dir)
    os.close(fd)
    archive = Path(tmp_name)
    try:
        with session.get(url, stream=True, timeout=(15, 120), allow_redirects=False) as response:
            response.raise_for_status()
            length = int(response.headers.get("Content-Length", "0") or 0)
            if length > MAX_ARCHIVE_BYTES:
                raise DownloadError("Download exceeds the archive size limit.")
            received = 0
            with archive.open("wb") as handle:
                for block in response.iter_content(chunk_size=1024 * 1024):
                    if not block:
                        continue
                    received += len(block)
                    if received > MAX_ARCHIVE_BYTES:
                        raise DownloadError("Download exceeded the archive size limit.")
                    handle.write(block)
        if not zipfile.is_zipfile(archive):
            raise DownloadError("Downloaded file is not a valid ZIP archive.")
        final_archive = target_dir / (Path(urlparse(url).path).name or "source.zip")
        os.replace(archive, final_archive)
        extracted = _safe_extract(final_archive, target_dir / "extracted")
        manifest = {
            "resource_id": resource_id, "title": item["title"], "publisher": item["publisher"],
            "source_url": url, "licence": item["licence"], "attribution": item["publisher"],
            "downloaded_archive": final_archive.name, "extracted_files": extracted,
            "downloaded_at_utc": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
            "note": "Rights-cleared source data only. Validate dataset schema, release and nutrient semantics before clinical use."
        }
        (target_dir / "download_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return manifest
    finally:
        if archive.exists():
            archive.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description="Download a rights-cleared Neuronox source dataset.")
    parser.add_argument("resource_id")
    args = parser.parse_args()
    try:
        result = download_resource(args.resource_id)
        print(json.dumps(result, indent=2))
    except (DownloadError, requests.RequestException) as exc:
        parser.error(str(exc))

if __name__ == "__main__":
    main()
