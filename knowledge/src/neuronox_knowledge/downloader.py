"""Policy-gated downloader: retries, verification, SHA-256, duplicate detection, no silent overwrite."""
import json
import os
import re
import shutil
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import db as dbm
from . import policy, registry
from .countries import get_plugin
from .errors import (ChecksumMismatch, DownloadError, DuplicateDocument, InvalidFile, NotFound,
                     OverwriteRefused, PolicyViolation)
from .hashing import sha256_file

USER_AGENT = "neuronox-knowledge/0.1 (licence-gated fetcher)"
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]")


@dataclass
class FetchResult:
    status: int
    content_type: str
    size: int


class UrllibFetcher:
    def fetch(self, url, dest, timeout=60.0):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest, "wb") as fh:
                shutil.copyfileobj(resp, fh, 1 << 16)
                status, ctype = resp.status, resp.headers.get("Content-Type")
        except urllib.error.HTTPError as exc:
            retry = exc.code in (408, 425, 429) or exc.code >= 500
            raise DownloadError(f"HTTP {exc.code} for {url}", retryable=retry, status=exc.code) from exc
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
            raise DownloadError(f"network error for {url}: {exc}", retryable=True) from exc
        return FetchResult(status, ctype or "", Path(dest).stat().st_size)


@dataclass
class Outcome:
    source_id: str
    status: str
    message: str = ""


def safe_filename(src):
    name = src.get("filename")
    if not name:
        base = os.path.basename((src.get("download_url") or "").split("?")[0]) or f"{src['source_id']}.pdf"
        name = _SAFE_NAME.sub("_", base)
    return name.lstrip(".") or f"{src['source_id']}.pdf"


def verify_file(path, filename):
    p = Path(path)
    if not p.exists() or p.stat().st_size == 0:
        raise InvalidFile("downloaded file is empty")
    head = p.read_bytes()[:1024]
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf" and not head.lstrip().startswith(b"%PDF-"):
        raise InvalidFile("file is not a PDF (missing %PDF header); possibly an HTML error/paywall page")
    if suffix in (".txt", ".md", ".html") and b"\x00" in head:
        raise InvalidFile("file looks binary but has a text extension")


class Downloader:
    def __init__(self, settings, conn, fetcher=None, max_attempts=4, backoff=1.0,
                 sleep=time.sleep, allow_http=False, timeout=60.0):
        self.settings, self.conn = settings, conn
        self.fetcher = fetcher or UrllibFetcher()
        self.max_attempts, self.backoff, self.sleep = max_attempts, backoff, sleep
        self.allow_http, self.timeout = allow_http, timeout

    def _log(self, sid, attempt, outcome, status=None, message=""):
        self.conn.execute(
            "INSERT INTO download_log(source_id, attempt, outcome, http_status, message) VALUES (?,?,?,?,?)",
            (sid, attempt, outcome, status, message))
        self.conn.commit()

    def _fail(self, sid, status, message):
        registry.set_state(self.conn, sid, download_status=status, last_error=message)
        self._log(sid, None, status, message=message)
        return Outcome(sid, status, message)

    def download(self, source_id):
        src = registry.get_source(self.conn, source_id)
        blockers = policy.download_gate(src)
        if blockers:
            return self._fail(source_id, "blocked_policy", "; ".join(blockers))
        url = src["download_url"]
        if not (url.startswith("https://") or (self.allow_http and url.startswith("http://"))):
            return self._fail(source_id, "blocked_policy", "download_url must be https")
        plugin = get_plugin(src["country"])
        if plugin is None:
            return self._fail(source_id, "blocked_policy", f"no country plugin for {src['country']!r}")
        filename = safe_filename(src)
        dest_dir = plugin.storage_dir(self.settings.knowledge_root, src["profession"], source_id)
        dest = dest_dir / filename
        root = self.settings.knowledge_root.resolve()
        if root not in dest.resolve().parents:
            return self._fail(source_id, "blocked_policy", "destination escapes knowledge root")

        if dest.exists():
            current = sha256_file(dest)
            if src["download_status"] == "downloaded" and src["checksum_sha256"] == current:
                return Outcome(source_id, "skipped_existing", "already downloaded, checksum unchanged")
            msg = f"{dest} already exists and is not a registered, intact download; refusing to overwrite"
            registry.set_state(self.conn, source_id, download_status="refused_overwrite", last_error=msg)
            self._log(source_id, None, "refused_overwrite", message=msg)
            return Outcome(source_id, "refused_overwrite", msg)

        dest_dir.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        last = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                res = self.fetcher.fetch(url, str(part), self.timeout)
                self._log(source_id, attempt, "fetched", res.status, f"{res.size} bytes")
                last = None
                break
            except DownloadError as exc:
                last = exc
                self._log(source_id, attempt, "retry" if exc.retryable else "error", exc.status, str(exc))
                if not exc.retryable or attempt == self.max_attempts:
                    break
                self.sleep(self.backoff * (2 ** (attempt - 1)))
        if last is not None:
            part.unlink(missing_ok=True)
            return self._fail(source_id, "failed", str(last))

        try:
            verify_file(part, filename)
            digest = sha256_file(part)
            pinned = src.get("expected_checksum_sha256")
            if pinned and pinned != digest:
                raise ChecksumMismatch(f"sha256 {digest} != pinned {pinned}")
            other = self.conn.execute(
                "SELECT source_id FROM sources WHERE checksum_sha256=? AND source_id<>?", (digest, source_id)).fetchone()
            if other:
                raise DuplicateDocument(f"identical content already registered as {other['source_id']}")
        except InvalidFile as exc:
            part.unlink(missing_ok=True)
            return self._fail(source_id, "invalid_file", str(exc))
        except ChecksumMismatch as exc:
            part.unlink(missing_ok=True)
            return self._fail(source_id, "checksum_mismatch", str(exc))
        except DuplicateDocument as exc:
            part.unlink(missing_ok=True)
            registry.set_state(self.conn, source_id, download_status="duplicate",
                               duplicate_of=str(exc).split()[-1], last_error=str(exc))
            self._log(source_id, None, "duplicate", message=str(exc))
            return Outcome(source_id, "duplicate", str(exc))

        os.replace(part, dest)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        provenance = {
            "source_id": source_id, "title": src["title"], "author": src["author"], "publisher": src["publisher"],
            "source_url": src["source_url"], "download_url": url, "licence": src["licence"],
            "licence_url": src["licence_url"], "attribution_required": src["attribution_required"],
            "attribution_text": src["attribution_text"], "redistribution_allowed": src["redistribution_allowed"],
            "licence_snapshot_sha256": src["licence_snapshot_sha256"], "checksum_sha256": digest,
            "retrieved_at": now, "note": "Written automatically; preserves attribution and licence information.",
        }
        (dest_dir / (filename + ".provenance.json")).write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
        registry.set_state(self.conn, source_id, download_status="downloaded", checksum_sha256=digest,
                           file_path=str(dest.relative_to(self.settings.home)), downloaded_at=now, last_error=None)
        dbm.audit(self.conn, source_id, "downloaded", digest)
        self.conn.commit()
        return Outcome(source_id, "downloaded", digest)

    def download_all_eligible(self):
        """Downloads ONLY sources passing every gate. Returns (outcomes, blocked{id: reasons})."""
        outcomes, blocked = [], {}
        for src in registry.list_sources(self.conn):
            reasons = policy.download_gate(src)
            if reasons:
                blocked[src["source_id"]] = reasons
            else:
                outcomes.append(self.download(src["source_id"]))
        return outcomes, blocked


def verify_all(settings, conn):
    """Re-hash every downloaded file. Returns list of (source_id, status, message)."""
    results = []
    for src in registry.list_sources(conn):
        if src["download_status"] != "downloaded":
            continue
        path = settings.home / (src["file_path"] or "")
        if not path.exists():
            results.append((src["source_id"], "missing", str(path)))
            continue
        digest = sha256_file(path)
        if digest != src["checksum_sha256"]:
            results.append((src["source_id"], "mismatch", f"{digest} != {src['checksum_sha256']}"))
        elif src.get("expected_checksum_sha256") and digest != src["expected_checksum_sha256"]:
            results.append((src["source_id"], "mismatch_pinned", digest))
        else:
            results.append((src["source_id"], "ok", digest))
    return results
