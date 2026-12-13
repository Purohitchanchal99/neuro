import os
import unittest
from unittest.mock import patch, Mock

import llm_provider as lp


class LLMProviderTests(unittest.TestCase):
    def test_default_provider_is_ollama(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(lp.active_provider(), "ollama")

    def test_unknown_provider_rejected(self):
        with patch.dict(os.environ, {"NEURONOX_LLM_PROVIDER": "unknown"}, clear=True):
            with self.assertRaises(lp.ModelProviderError):
                lp.active_provider()

    def test_openai_is_disabled_by_default(self):
        with patch.dict(os.environ, {"NEURONOX_LLM_PROVIDER": "openai"}, clear=True):
            with self.assertRaisesRegex(lp.ModelProviderError, "disabled"):
                lp.generate([{"role": "user", "content": "hello"}])

    def test_openai_requires_api_key_and_model(self):
        env = {"NEURONOX_LLM_PROVIDER": "openai", "NEURONOX_ALLOW_EXTERNAL_MODEL": "1"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(lp.ModelProviderError, "OPENAI_API_KEY"):
                lp.generate([{"role": "user", "content": "hello"}])

    def test_patient_context_removed_from_external_request_by_default(self):
        env = {"NEURONOX_LLM_PROVIDER": "openai", "NEURONOX_ALLOW_EXTERNAL_MODEL": "1",
               "OPENAI_API_KEY": "test-key", "OPENAI_MODEL": "test-model"}
        response = Mock(); response.raise_for_status.return_value = None
        response.json.return_value = {"output_text": "safe answer"}
        with patch.dict(os.environ, env, clear=True), patch.object(lp.requests, "post", return_value=response) as post:
            result = lp.generate([{"role": "system", "content": "Patient context: private note"}],
                                 patient_context="private note")
        self.assertEqual(result, "safe answer")
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["store"], False)
        self.assertNotIn("private note", sent["input"][0]["content"])

    def test_patient_context_can_only_be_shared_with_second_explicit_flag(self):
        env = {"NEURONOX_LLM_PROVIDER": "openai", "NEURONOX_ALLOW_EXTERNAL_MODEL": "1",
               "NEURONOX_ALLOW_EXTERNAL_PATIENT_CONTEXT": "1", "OPENAI_API_KEY": "test-key",
               "OPENAI_MODEL": "test-model"}
        response = Mock(); response.raise_for_status.return_value = None
        response.json.return_value = {"output_text": "answer"}
        with patch.dict(os.environ, env, clear=True), patch.object(lp.requests, "post", return_value=response) as post:
            lp.generate([{"role": "system", "content": "private note"}], patient_context="private note")
        self.assertIn("private note", post.call_args.kwargs["json"]["input"][0]["content"])

    def test_ollama_adapter(self):
        env = {"NEURONOX_LLM_PROVIDER": "ollama", "LLM_MODEL": "qwen-test"}
        response = Mock(); response.raise_for_status.return_value = None
        response.json.return_value = {"message": {"content": "hello from local model"}}
        with patch.dict(os.environ, env, clear=True), patch.object(lp.requests, "post", return_value=response) as post:
            result = lp.generate([{"role": "user", "content": "hello"}])
        self.assertEqual(result, "hello from local model")
        self.assertEqual(post.call_args.kwargs["json"]["model"], "qwen-test")


if __name__ == "__main__":
    unittest.main()
