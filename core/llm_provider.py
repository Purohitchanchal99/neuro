"""Replaceable model adapters for Ollama and OpenAI Responses API.

Ollama remains the local development default. OpenAI is opt-in, server-side only,
and is blocked unless external processing is explicitly enabled. Patient-specific
memory is withheld from external providers unless a second explicit flag is set.
"""
from __future__ import annotations
import os
from typing import Any
import requests


class ModelProviderError(RuntimeError):
    pass


def _truthy(name: str) -> bool:
    return os.getenv(name, "0").strip().lower() in {"1", "true", "yes", "on"}


def active_provider() -> str:
    provider = os.getenv("NEURONOX_LLM_PROVIDER", "ollama").strip().lower()
    if provider not in {"ollama", "openai"}:
        raise ModelProviderError("Unsupported model provider. Choose ollama or openai.")
    return provider


def _without_private_context(messages: list[dict[str, Any]], patient_context: str | None) -> list[dict[str, Any]]:
    if not patient_context or _truthy("NEURONOX_ALLOW_EXTERNAL_PATIENT_CONTEXT"):
        return messages
    safe = []
    for message in messages:
        item = dict(message)
        content = item.get("content")
        if isinstance(content, str):
            item["content"] = content.replace(patient_context, "[Private patient context withheld from external model.]")
        safe.append(item)
    return safe


def generate(messages: list[dict[str, Any]], *, patient_context: str | None = None,
             timeout: int = 180) -> str:
    provider = active_provider()
    if provider == "ollama":
        url = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
        model = os.getenv("LLM_MODEL", "qwen2.5:7b")
        try:
            response = requests.post(url, timeout=timeout, json={
                "model": model, "messages": messages, "stream": False,
                "options": {"temperature": 0.2}})
            response.raise_for_status()
            text = response.json().get("message", {}).get("content", "")
        except Exception as exc:
            raise ModelProviderError("Ollama request failed.") from exc
        if not isinstance(text, str) or not text.strip():
            raise ModelProviderError("Ollama returned an empty response.")
        return text.strip()

    if not _truthy("NEURONOX_ALLOW_EXTERNAL_MODEL"):
        raise ModelProviderError("External model calls are disabled. Enable only after privacy and data-processing review.")
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_MODEL", "").strip()
    if not api_key or not model:
        raise ModelProviderError("OpenAI provider requires OPENAI_API_KEY and OPENAI_MODEL.")
    outbound = _without_private_context(messages, patient_context)
    try:
        response = requests.post(
            os.getenv("OPENAI_API_URL", "https://api.openai.com/v1/responses"),
            timeout=timeout,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": model, "input": outbound, "store": False,
                  "temperature": 0.2},
        )
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:
        raise ModelProviderError("OpenAI Responses API request failed.") from exc
    text = payload.get("output_text")
    if not text:
        parts = []
        for output in payload.get("output", []):
            for content in output.get("content", []):
                if content.get("type") in {"output_text", "text"} and content.get("text"):
                    parts.append(content["text"])
        text = "\n".join(parts)
    if not isinstance(text, str) or not text.strip():
        raise ModelProviderError("OpenAI returned an empty response.")
    return text.strip()
