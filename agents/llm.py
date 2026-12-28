from __future__ import annotations

import time
from typing import TypeVar
from google import genai
from google.genai import types
from pydantic import BaseModel

from app.config import settings

T = TypeVar("T", bound=BaseModel)


class GeminiClient:
    """Thin wrapper around google-genai for structured Pydantic outputs."""

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model = model or settings.gemini_model
        self._client = genai.Client(api_key=self.api_key) if self.api_key else None

    @property
    def is_configured(self) -> bool:
        return self._client is not None

    def generate_structured(
        self,
        prompt: str,
        schema: type[T],
        system_instruction: str,
        max_retries: int = 3,
    ) -> T:
        if self._client is None:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

        last_exc: Exception | None = None
        for attempt in range(max_retries):
            try:
                response = self._client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        response_schema=schema,
                        temperature=0.1,
                    ),
                )
                if response.parsed is not None and isinstance(response.parsed, schema):
                    return response.parsed
                return schema.model_validate_json(response.text or "{}")
            except Exception as exc:
                last_exc = exc
                msg = str(exc)
                is_transient = any(code in msg for code in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED"))
                if not is_transient or attempt == max_retries - 1:
                    raise
                time.sleep(1.5 * (2**attempt))
        raise last_exc  # pragma: no cover
