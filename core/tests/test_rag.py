import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import ingest
from rag import RAGIndexError, load_index, retrieve


class FakeEmbedder:
    def encode(self, texts, normalize_embeddings=True, show_progress_bar=False):
        return np.asarray([[1.0, 0.0] for _ in texts], dtype=np.float32)


class RAGIndexTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.index = self.root / "index.npy"
        self.chunks = self.root / "chunks.json"
        self.manifest = self.root / "index_manifest.json"

    def tearDown(self):
        self.tmp.cleanup()

    def _write_index(self, model="test-embedder"):
        vectors = np.asarray([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
        chunks = [{"source": "a.pdf (p1)", "text": "alpha", "category": "guidelines"},
                  {"source": "b.pdf (p2)", "text": "beta", "category": "mbbs"}]
        np.save(self.index, vectors)
        self.chunks.write_text(json.dumps(chunks), encoding="utf-8")
        from rag import sha256_file
        self.manifest.write_text(json.dumps({
            "schema_version": 3, "embedding_model": model, "chunk_count": 2,
            "source_count": 2, "vector_dimension": 2,
            "files": {"vectors_sha256": sha256_file(self.index), "chunks_sha256": sha256_file(self.chunks)}
        }), encoding="utf-8")

    def test_no_index_is_supported_for_safety_only_mode(self):
        vectors, chunks, manifest = load_index(self.index, self.chunks, self.manifest, "test-embedder")
        self.assertIsNone(vectors)
        self.assertEqual(chunks, [])
        self.assertIsNone(manifest)

    def test_partial_index_fails_closed(self):
        np.save(self.index, np.asarray([[1.0, 0.0]], dtype=np.float32))
        with self.assertRaisesRegex(RAGIndexError, "incomplete"):
            load_index(self.index, self.chunks, self.manifest)

    def test_valid_index_loads_and_checks_model(self):
        self._write_index()
        vectors, chunks, manifest = load_index(self.index, self.chunks, self.manifest, "test-embedder")
        self.assertEqual(vectors.shape, (2, 2))
        self.assertEqual(len(chunks), 2)
        self.assertEqual(manifest["embedding_model"], "test-embedder")
        with self.assertRaisesRegex(RAGIndexError, "does not match"):
            load_index(self.index, self.chunks, self.manifest, "different-model")

    def test_tampered_chunks_fail_integrity_check(self):
        self._write_index()
        self.chunks.write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(RAGIndexError, "integrity"):
            load_index(self.index, self.chunks, self.manifest)

    def test_old_manifest_requires_rebuild(self):
        self._write_index()
        data = json.loads(self.manifest.read_text())
        data["schema_version"] = 2
        self.manifest.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(RAGIndexError, "outdated"):
            load_index(self.index, self.chunks, self.manifest)

    def test_vector_chunk_count_mismatch_fails(self):
        self._write_index()
        self.chunks.write_text(json.dumps([{"text": "only one"}]), encoding="utf-8")
        from rag import sha256_file
        data = json.loads(self.manifest.read_text())
        data["files"]["chunks_sha256"] = sha256_file(self.chunks)
        self.manifest.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(RAGIndexError, "dimensions"):
            load_index(self.index, self.chunks, self.manifest)

    def test_retrieval_uses_bonus_and_returns_top_match(self):
        vectors = np.asarray([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
        chunks = [{"text": "guideline"}, {"text": "book"}]
        docs, score = retrieve("test query", vectors, chunks, FakeEmbedder(), np.asarray([0.0, 0.1]), 1)
        self.assertEqual(docs, [chunks[0]])
        self.assertAlmostEqual(score, 1.0)

    def test_retrieval_rejects_embedding_dimension_mismatch(self):
        class WrongDimensionEmbedder:
            def encode(self, texts, normalize_embeddings=True):
                return np.asarray([[1.0, 0.0, 0.0]], dtype=np.float32)
        vectors = np.asarray([[1.0, 0.0]], dtype=np.float32)
        with self.assertRaisesRegex(RAGIndexError, "dimension"):
            retrieve("query", vectors, [{"text": "x"}], WrongDimensionEmbedder())

    def test_empty_query_returns_no_results(self):
        docs, score = retrieve("  ", np.asarray([[1.0, 0.0]]), [{"text": "x"}], FakeEmbedder())
        self.assertEqual(docs, [])
        self.assertEqual(score, 0.0)

    def test_ingestion_writes_hash_verified_manifest_and_model_name(self):
        item = {"source": "guide.txt (p1)", "source_id": "src-1", "text": "reviewed text", "category": "guidelines"}
        with patch.object(ingest, "SentenceTransformer", return_value=FakeEmbedder()), \
             patch.object(ingest, "eligible_sources", return_value={"guide.txt": {"source_id": "src-1"}}), \
             patch.object(ingest, "build_items", return_value=[item]), \
             patch.dict("os.environ", {"NEURONOX_EMBEDDING_MODEL": "test-embedder"}):
            manifest = ingest.build_index(output_dir=self.root)
        self.assertEqual(manifest["schema_version"], 3)
        self.assertEqual(manifest["embedding_model"], "test-embedder")
        vectors, chunks, loaded = load_index(self.index, self.chunks, self.manifest, "test-embedder")
        self.assertEqual(vectors.shape, (1, 2))
        self.assertEqual(chunks[0]["source_id"], "src-1")
        self.assertEqual(loaded["files"], manifest["files"])


if __name__ == "__main__":
    unittest.main()
