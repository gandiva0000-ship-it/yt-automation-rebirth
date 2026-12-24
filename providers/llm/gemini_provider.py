"""Gemini API Free Tier provider using the current `google-genai` SDK."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import TypeVar

from google import genai
from pydantic import BaseModel

from providers.llm.base import LLMResponse, MissingLLMKeyError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

DEFAULT_FREE_MODELS = (
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
)


def is_transient_error(exc: Exception) -> bool:
    text = f"{type(exc).__name__} {exc}".lower()
    return any(
        token in text
        for token in (
            "429",
            "503",
            "504",
            "resource_exhausted",
            "rate",
            "quota",
            "timeout",
            "timed out",
            "unavailable",
            "deadline_exceeded",
        )
    )


class GeminiLLMProvider:
    """Rate-limit-aware Gemini structured JSON provider with disk caching & model fallback."""

    def __init__(
        self,
        api_key: str,
        *,
        primary_model: str = "gemini-3.8-flash",
        fallback_models: tuple[str, ...] = ("gemini-3.5-flash-lite", "gemini-4-hydrogen"),
        max_retries_per_model: int = 1,
        min_request_interval_sec: float = 2.0,
    ) -> None:
        self._api_key = api_key.strip()
        self._models = self._dedupe_models([primary_model, *fallback_models])
        self._max_retries = max_retries_per_model
        self._min_interval = min_request_interval_sec
        self._last_call_ts = 0.0
        self._client: genai.Client | None = None
        self._unhealthy_models: set[str] = set()
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.api_calls = 0

    @staticmethod
    def _dedupe_models(models: list[str]) -> list[str]:
        seen: set[str] = set()
        ordered: list[str] = []
        for m in models:
            m = m.strip()
            if m and m not in seen:
                seen.add(m)
                ordered.append(m)
        return ordered or list(DEFAULT_FREE_MODELS)

    def _get_client(self) -> genai.Client:
        if not self._api_key:
            raise MissingLLMKeyError(
                "GEMINI_API_KEY is missing. Set it in .env or GitHub Secrets to run live LLM stages."
            )
        if self._client is None:
            self._client = genai.Client(
                api_key=self._api_key,
                http_options={
                    "timeout": 45000,
                    "retry_options": {"attempts": 1},
                },
            )
        return self._client

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_call_ts
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_call_ts = time.monotonic()

    @staticmethod
    def _cache_path(
        cache_dir: Path,
        model_list: list[str],
        system_instruction: str,
        prompt: str,
        response_model: type[T],
    ) -> Path:
        digest = hashlib.sha256(
            json.dumps(
                {
                    "models": model_list,
                    "schema": response_model.__name__,
                    "system": system_instruction,
                    "prompt": prompt,
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()[:24]
        return cache_dir / f"llm_{response_model.__name__}_{digest}.json"

    def generate_structured(
        self,
        *,
        prompt: str,
        response_model: type[T],
        system_instruction: str = "",
        cache_dir: Path | None = None,
        temperature: float = 0.4,
    ) -> LLMResponse[T]:
        if cache_dir is not None:
            cache_dir.mkdir(parents=True, exist_ok=True)
            cache_file = self._cache_path(
                cache_dir, self._models, system_instruction, prompt, response_model
            )
            if cache_file.exists():
                payload = json.loads(cache_file.read_text(encoding="utf-8"))
                return LLMResponse(
                    data=response_model.model_validate(payload["data"]),
                    model=payload.get("model", "cached"),
                    input_tokens=0,
                    output_tokens=0,
                    cached=True,
                )

        client = self._get_client()
        schema = response_model.model_json_schema()
        last_exc: Exception | None = None

        ordered_models = [m for m in self._models if m not in self._unhealthy_models] or list(self._models)

        for model_name in ordered_models:
            for attempt in range(1, self._max_retries + 1):
                self._throttle()
                try:
                    kwargs: dict[str, object] = {
                        "model": model_name,
                        "input": prompt,
                        "response_format": {
                            "type": "text",
                            "mime_type": "application/json",
                            "schema": schema,
                        },
                        "generation_config": {"temperature": temperature},
                    }
                    if system_instruction:
                        kwargs["system_instruction"] = system_instruction

                    interaction = client.interactions.create(timeout=45.0, **kwargs)
                    raw_text = (interaction.output_text or "").strip()
                    parsed = response_model.model_validate_json(raw_text)

                    usage = getattr(interaction, "usage", None)
                    in_tok = int(getattr(usage, "total_input_tokens", 0) or 0)
                    out_tok = int(getattr(usage, "total_output_tokens", 0) or 0)
                    self.total_input_tokens += in_tok
                    self.total_output_tokens += out_tok
                    self.api_calls += 1

                    if cache_dir is not None:
                        cache_file.write_text(
                            json.dumps(
                                {
                                    "model": model_name,
                                    "data": parsed.model_dump(mode="json"),
                                },
                                ensure_ascii=False,
                                indent=2,
                            ),
                            encoding="utf-8",
                        )

                    return LLMResponse(
                        data=parsed,
                        model=model_name,
                        input_tokens=in_tok,
                        output_tokens=out_tok,
                        cached=False,
                    )
                except Exception as exc:
                    last_exc = exc
                    logger.warning(
                        "Gemini call failed (model=%s, attempt=%d/%d): %s",
                        model_name,
                        attempt,
                        self._max_retries,
                        type(exc).__name__,
                    )
                    if is_transient_error(exc):
                        if attempt < self._max_retries:
                            time.sleep(2.0 * (2**attempt))
                            continue
                        self._unhealthy_models.add(model_name)
                    break

        assert last_exc is not None
        raise last_exc
