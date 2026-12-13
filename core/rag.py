"""Fail-closed loading and retrieval for Neuronox's versioned knowledge index."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np

DEFAULT_EMBEDDING_MODEL = "intfloat/multilingual-e5-small"


class RAGIndexError(RuntimeError):
    """Raised when the vector index and its provenance manifest cannot be trusted."""


def sha256_file(path: Path | str) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_index(index_path: Path | str = "index.npy", chunks_path: Path | str = "chunks.json",
               manifest_path: Path | str = "index_manifest.json", expected_model: str | None = None):
    """Load a complete, hash-verified index; return None when no index exists."""
    paths = [Path(index_path), Path(chunks_path), Path(manifest_path)]
    present = [p.is_file() for p in paths]
    if not any(present):
        return None, [], None
    if not all(present):
        raise RAGIndexError("Knowledge index is incomplete. Rebuild it with python ingest.py.")
    try:
        manifest = json.loads(paths[2].read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or manifest.get("schema_version") != 3:
            raise RAGIndexError("Knowledge index manifest is outdated. Rebuild it with python ingest.py.")
        model_name = manifest.get("embedding_model")
        if not model_name or (expected_model and model_name != expected_model):
            raise RAGIndexError("Embedding model does not match the index. Set NEURONOX_EMBEDDING_MODEL to the indexed model or rebuild the index.")
        expected_hashes = manifest.get("files") or {}
        for key, path in (("vectors_sha256", paths[0]), ("chunks_sha256", paths[1])):
            if expected_hashes.get(key) != sha256_file(path):
                raise RAGIndexError("Knowledge index integrity check failed. Rebuild the index from approved sources.")
        vectors = np.load(paths[0], allow_pickle=False)
        chunks = json.loads(paths[1].read_text(encoding="utf-8"))
    except RAGIndexError:
        raise
    except Exception as exc:
        raise RAGIndexError("Knowledge index could not be read safely. Rebuild it with python ingest.py.") from exc
    if not isinstance(chunks, list) or vectors.ndim != 2 or len(chunks) != vectors.shape[0]:
        raise RAGIndexError("Knowledge index dimensions are inconsistent. Rebuild it with python ingest.py.")
    if manifest.get("chunk_count") != len(chunks) or manifest.get("vector_dimension") != vectors.shape[1]:
        raise RAGIndexError("Knowledge index manifest does not match its contents. Rebuild it with python ingest.py.")
    return vectors.astype(np.float32, copy=False), chunks, manifest


def retrieve(query: str, vectors: np.ndarray, chunks: list[dict[str, Any]], embedder,
             bonuses: np.ndarray | None = None, k: int = 4):
    if vectors is None or not chunks or embedder is None:
        return [], 0.0
    if not isinstance(query, str) or not query.strip():
        return [], 0.0
    qv = np.asarray(embedder.encode(["query: " + query], normalize_embeddings=True)[0], dtype=np.float32)
    if qv.ndim != 1 or qv.shape[0] != vectors.shape[1]:
        raise RAGIndexError("Query embedding dimension does not match the knowledge index. Rebuild with the configured embedding model.")
    scores = vectors @ qv
    if bonuses is not None:
        if len(bonuses) != len(scores):
            raise RAGIndexError("Retrieval category metadata does not match the knowledge index.")
        scores = scores + bonuses
    top = np.argsort(scores)[::-1][:max(1, int(k))]
    return [chunks[int(i)] for i in top], float(scores[int(top[0])])
