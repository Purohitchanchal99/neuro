"""Build Neuronox's page-aware index from legally cleared, clinician-reviewed sources only.

A file must be registered in knowledge/sources.json, have commercial_use=yes,
review_status=approved, and match its registered SHA-256 digest. Unknown or changed
files are skipped. This is a rights/review workflow guard, not legal advice.
"""
import json
import os
import argparse
import hashlib
import tempfile
from pathlib import Path
import numpy as np
from pypdf import PdfReader
from source_registry import KNOWLEDGE_DIR, eligible_sources
from rag import DEFAULT_EMBEDDING_MODEL, sha256_file
try:
    from sentence_transformers import SentenceTransformer
except ImportError:
    SentenceTransformer = None
try:
    import pytesseract
    from PIL import Image
except ImportError:
    pytesseract = None


def read_pages(path):
    path = str(path)
    low = path.lower()
    if low.endswith(".pdf"):
        return [(f"p{n+1}", p.extract_text() or "") for n, p in enumerate(PdfReader(path).pages)]
    if low.endswith((".jpg", ".jpeg", ".png")):
        if pytesseract is None:
            print("Skipping photo (install pytesseract + tesseract for OCR):", path)
            return []
        return [("", pytesseract.image_to_string(Image.open(path), lang="eng+hin"))]
    return [("", Path(path).read_text(encoding="utf-8", errors="ignore"))]


def chunk(text, size=900, overlap=150):
    out, i = [], 0
    while i < len(text):
        piece = text[i:i + size]
        if piece.strip():
            out.append(piece)
        i += size - overlap
    return out


def build_items(eligible, knowledge_dir=KNOWLEDGE_DIR):
    items = []
    for rel, metadata in sorted(eligible.items()):
        path = Path(knowledge_dir) / rel
        # Recheck the fingerprint around extraction to avoid indexing a file changed
        # after the registry eligibility check.
        import hashlib
        def fingerprint():
            h = hashlib.sha256()
            with path.open("rb") as handle:
                for block in iter(lambda: handle.read(1024 * 1024), b""):
                    h.update(block)
            return h.hexdigest()
        if fingerprint() != metadata.get("sha256"):
            print(f"Skipping changed source; re-register and re-review: {rel}")
            continue
        extracted_pages = read_pages(path)
        if fingerprint() != metadata.get("sha256"):
            print(f"Skipping source changed during extraction: {rel}")
            continue
        for page, text in extracted_pages:
            for index, piece in enumerate(chunk(text)):
                if len(piece.strip()) <= 100:
                    continue
                page_ref = f"{rel} ({page})" if page else rel
                items.append({
                    "source": page_ref, "source_id": metadata["source_id"],
                    "source_title": metadata["title"], "publisher": metadata.get("publisher", ""),
                    "jurisdiction": metadata.get("jurisdiction", ""), "specialty": metadata.get("specialty", "general"),
                    "edition": metadata.get("edition", ""), "publication_date": metadata.get("publication_date", ""),
                    "licence_name": metadata.get("licence_name", ""), "licence_url": metadata.get("licence_url", ""),
                    "attribution": metadata.get("attribution", ""), "reviewer": metadata.get("reviewer", ""),
                    "review_date": metadata.get("review_date", ""), "effective_date": metadata.get("effective_date", ""),
                    "source_version": metadata.get("version", 1), "page": page, "chunk_index": index,
                    "category": metadata.get("specialty", "general"), "text": piece,
                })
    return items


def build_index(knowledge_dir=KNOWLEDGE_DIR, registry_path=None, output_dir="."):
    if SentenceTransformer is None:
        raise RuntimeError("sentence-transformers is missing. Install requirements.txt before building the RAG index.")
    eligible = eligible_sources(registry_path) if registry_path else eligible_sources()
    if not eligible:
        raise RuntimeError("No eligible sources. Register each file, confirm commercial-use rights, and obtain reviewer approval.")
    items = build_items(eligible, knowledge_dir)
    if not items:
        raise RuntimeError("Eligible sources contained no extractable text. Check PDF text/OCR and file contents.")
    model_name = os.getenv("NEURONOX_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
    model = SentenceTransformer(model_name)
    vectors = np.asarray(model.encode(["passage: " + item["text"] for item in items],
                                      normalize_embeddings=True, show_progress_bar=True), dtype=np.float32)
    if vectors.ndim != 2 or vectors.shape[0] != len(items):
        raise RuntimeError("Embedding model returned an invalid vector matrix; index was not written.")
    out = Path(output_dir); out.mkdir(parents=True, exist_ok=True)
    index_path, chunks_path, manifest_path = out / "index.npy", out / "chunks.json", out / "index_manifest.json"
    temps = []
    try:
        fd, index_tmp = tempfile.mkstemp(prefix=".index-", suffix=".npy.tmp", dir=out); os.close(fd); temps.append(index_tmp)
        with open(index_tmp, "wb") as handle:
            np.save(handle, vectors, allow_pickle=False)
            handle.flush(); os.fsync(handle.fileno())
        fd, chunks_tmp = tempfile.mkstemp(prefix=".chunks-", suffix=".json.tmp", dir=out); os.close(fd); temps.append(chunks_tmp)
        with open(chunks_tmp, "w", encoding="utf-8") as handle:
            json.dump(items, handle, ensure_ascii=False)
            handle.flush(); os.fsync(handle.fileno())
        manifest = {"schema_version": 3, "embedding_model": model_name,
                    "chunk_count": len(items), "source_count": len({x["source_id"] for x in items}),
                    "vector_dimension": int(vectors.shape[1]),
                    "source_ids": sorted({x["source_id"] for x in items}),
                    "built_at": __import__("time").time(),
                    "files": {"vectors_sha256": sha256_file(index_tmp), "chunks_sha256": sha256_file(chunks_tmp)}}
        fd, manifest_tmp = tempfile.mkstemp(prefix=".manifest-", suffix=".json.tmp", dir=out); os.close(fd); temps.append(manifest_tmp)
        with open(manifest_tmp, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False, indent=2)
            handle.flush(); os.fsync(handle.fileno())
        # Manifest is replaced last. A crash during replacement leaves a detectable mismatch,
        # so the app fails closed instead of silently serving a mixed-generation index.
        os.replace(index_tmp, index_path); temps.remove(index_tmp)
        os.replace(chunks_tmp, chunks_path); temps.remove(chunks_tmp)
        os.replace(manifest_tmp, manifest_path); temps.remove(manifest_tmp)
        return manifest
    finally:
        for name in temps:
            try: os.unlink(name)
            except FileNotFoundError: pass

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the Neuronox RAG index from approved sources.")
    parser.add_argument("--output-dir", default=".", help="Directory for index.npy, chunks.json and index_manifest.json")
    args = parser.parse_args()
    result = build_index(output_dir=args.output_dir)
    print(f"Indexed {result['chunk_count']} chunks from {result['source_count']} cleared sources using {result['embedding_model']}.")
