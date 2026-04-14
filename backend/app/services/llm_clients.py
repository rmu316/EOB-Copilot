"""Thin wrappers around the LLM SDKs.

Keeping the provider specifics in one module makes it trivial to:
  * add a new provider (Gemini, Bedrock, etc.),
  * mock the clients out in tests, and
  * enforce a single retry / telemetry policy.
"""
from __future__ import annotations

import base64
import json
import logging
from functools import lru_cache
from typing import Any

from anthropic import AsyncAnthropic
from openai import AsyncOpenAI
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def anthropic_client() -> AsyncAnthropic:
    settings = get_settings()
    return AsyncAnthropic(api_key=settings.anthropic_api_key or "missing")


@lru_cache
def openai_client() -> AsyncOpenAI:
    settings = get_settings()
    return AsyncOpenAI(api_key=settings.openai_api_key or "missing")


RETRY = dict(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    retry=retry_if_exception_type(Exception),
    reraise=True,
)


async def claude_json(
    model: str,
    system: str,
    user_text: str,
    *,
    images: list[bytes] | None = None,
    pdfs: list[bytes] | None = None,
    max_tokens: int = 4096,
    temperature: float = 0.0,
) -> dict[str, Any]:
    """Invoke Claude and parse a JSON object out of its response.

    The prompts in `app/prompts/*.py` always instruct the model to respond
    with a single JSON object — we parse defensively here.
    """
    client = anthropic_client()

    content: list[dict[str, Any]] = []
    for img in images or []:
        content.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/png",
                    "data": base64.b64encode(img).decode("utf-8"),
                },
            }
        )
    for pdf in pdfs or []:
        content.append(
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": base64.b64encode(pdf).decode("utf-8"),
                },
            }
        )
    content.append({"type": "text", "text": user_text})

    async for attempt in AsyncRetrying(**RETRY):
        with attempt:
            resp = await client.messages.create(
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                system=system,
                messages=[{"role": "user", "content": content}],
            )
            text_parts = [b.text for b in resp.content if getattr(b, "type", "") == "text"]
            raw = "".join(text_parts).strip()
            return _parse_json_block(raw)

    raise RuntimeError("unreachable")  # pragma: no cover


def _parse_json_block(raw: str) -> dict[str, Any]:
    """Extract the first JSON object from a model response.

    Models sometimes wrap JSON in ```json fences or add a leading sentence.
    We locate the outermost braces and parse that.
    """
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError(f"Model response did not contain JSON: {raw[:200]!r}")
    blob = raw[start : end + 1]
    try:
        return json.loads(blob)
    except json.JSONDecodeError as exc:
        log.warning("JSON parse failed, attempting loose fix: %s", exc)
        # One-shot loose fix: strip trailing commas.
        cleaned = blob.replace(",\n}", "\n}").replace(",\n]", "\n]")
        return json.loads(cleaned)


async def openai_embed(texts: list[str]) -> list[list[float]]:
    settings = get_settings()
    client = openai_client()
    async for attempt in AsyncRetrying(**RETRY):
        with attempt:
            resp = await client.embeddings.create(
                model=settings.embedding_model,
                input=texts,
                dimensions=settings.embedding_dimensions,
            )
            return [d.embedding for d in resp.data]
    raise RuntimeError("unreachable")  # pragma: no cover
