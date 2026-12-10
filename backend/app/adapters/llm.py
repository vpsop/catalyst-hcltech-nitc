"""Groq chat client that returns parsed JSON."""

from __future__ import annotations

import json
from functools import lru_cache

from groq import Groq

from app.config import get_settings


class LLMError(RuntimeError):
    pass


@lru_cache
def get_client() -> Groq:
    settings = get_settings()
    key = settings.groq_api_key.get_secret_value() if settings.groq_api_key else ""
    if not key:
        raise LLMError("GROQ_API_KEY is not set in backend/.env")
    return Groq(api_key=key, timeout=settings.llm_timeout_s, max_retries=2)


def chat_json(system: str, user: str, *, temperature: float = 0.0) -> dict:
    """One chat completion in JSON mode. The prompt must ask for a JSON object."""
    resp = get_client().chat.completions.create(
        model=get_settings().groq_model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        response_format={"type": "json_object"},
        temperature=temperature,
    )
    content = resp.choices[0].message.content or ""
    try:
        data = json.loads(content)
    except json.JSONDecodeError as e:
        raise LLMError(f"model did not return valid JSON: {content[:200]!r}") from e
    if not isinstance(data, dict):
        raise LLMError("model returned JSON that is not an object")
    return data
