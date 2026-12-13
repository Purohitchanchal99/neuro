import os
import json
import unittest
from unittest.mock import patch

import knowledge_client
from citation_grounding import check_citation_grounding


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


class KnowledgeIntegrationTests(unittest.TestCase):
    def test_citation_grounding_supported_and_unsupported_claims(self):
        docs = [{"text": "Adults should drink water and seek care for severe breathing difficulty."}]
        grounded = check_citation_grounding("Severe breathing difficulty requires urgent care.", docs)
        weak = check_citation_grounding("A new moon cure removes every disease immediately.", docs)
        self.assertIn(grounded["status"], ("mostly_grounded", "partially_grounded"))
        self.assertEqual(weak["status"], "weakly_grounded")

    def test_knowledge_api_client_returns_page_metadata(self):
        search_payload = {"results": [{
            "score": 3.1,
            "citation": {"source_id": "india-guideline", "page_number": 7,
                         "title": "India Guideline", "country": "India",
                         "specialty": "general", "edition": "2026"},
        }]}
        page_payload = {"text": "Red flags require urgent clinical assessment.",
                        "citation": search_payload["results"][0]["citation"]}

        def fake_urlopen(_request, timeout=5.0):
            if "/search?" in _request.full_url:
                return FakeResponse(search_payload)
            return FakeResponse(page_payload)

        with patch.dict(os.environ, {"NEURONOX_KNOWLEDGE_API_URL": "http://127.0.0.1:8780"}), \
             patch("knowledge_client.urlopen", side_effect=fake_urlopen):
            docs, score = knowledge_client.search_knowledge("red flags", k=4)

        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0]["source_id"], "india-guideline")
        self.assertEqual(docs[0]["page"], "p7")
        self.assertEqual(docs[0]["text"], "Red flags require urgent clinical assessment.")
        self.assertEqual(score, 3.1)

    def test_missing_api_url_is_noop(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("NEURONOX_KNOWLEDGE_API_URL", None)
            self.assertEqual(knowledge_client.search_knowledge("query"), ([], 0.0))


if __name__ == "__main__":
    unittest.main()
