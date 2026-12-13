"""Text extraction preserving page, chapter and section references."""
import re
from dataclasses import dataclass
from pathlib import Path

from .errors import IngestionError


@dataclass
class PageRecord:
    page_no: int
    page_label: str
    chapter: str
    section: str
    text: str


def _outline_entries(reader):
    entries = []

    def walk(items, level):
        for item in items:
            if isinstance(item, list):
                walk(item, level + 1)
                continue
            try:
                page = reader.get_destination_page_number(item)
            except Exception:
                continue
            if page is None or page < 0:
                continue
            entries.append((level, str(item.title).strip(), page))

    try:
        walk(reader.outline, 0)
    except Exception:
        return []
    return entries


def extract_pdf(path):
    from pypdf import PdfReader
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            raise IngestionError("PDF is encrypted; encryption/DRM is never bypassed")
        n = len(reader.pages)
        outline = _outline_entries(reader)
        try:
            labels = list(reader.page_labels)
        except Exception:
            labels = [str(i + 1) for i in range(n)]
        records = []
        for i in range(n):
            chapter = section = None
            chapter_page = -1
            for level, title, pg in outline:
                if pg <= i and level == 0:
                    chapter, chapter_page = title, pg
            for level, title, pg in outline:
                if level == 1 and chapter_page <= pg <= i:
                    section = title
            text = (reader.pages[i].extract_text() or "").strip()
            records.append(PageRecord(i + 1, labels[i] if i < len(labels) else str(i + 1), chapter, section, text))
        return records
    except IngestionError:
        raise
    except Exception as exc:
        raise IngestionError(f"cannot read PDF: {exc}") from exc


def extract_text_file(path):
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    suffix = Path(path).suffix.lower()
    pages = raw.split("\f") if "\f" in raw else [raw]
    records, chapter, section = [], None, None
    for i, page in enumerate(pages, start=1):
        if suffix == ".md":
            for line in page.splitlines():
                m = re.match(r"^(#{1,2})\s+(.*)$", line)
                if m:
                    if len(m.group(1)) == 1:
                        chapter, section = m.group(2).strip(), None
                    else:
                        section = m.group(2).strip()
        records.append(PageRecord(i, str(i), chapter, section, page.strip()))
    return records


def extract_document(path):
    suffix = Path(path).suffix.lower()
    if suffix == ".pdf":
        return extract_pdf(path)
    if suffix in (".txt", ".md"):
        return extract_text_file(path)
    raise IngestionError(f"unsupported file type {suffix!r} in Phase 1 (pdf, txt, md)")
