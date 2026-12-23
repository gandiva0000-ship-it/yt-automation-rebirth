"""Abstract LLM provider protocol and usage tracking structures."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class MissingLLMKeyError(RuntimeError):
    """Raised when Gemini API execution is requested without an API key."""


@dataclass
class LLMResponse[T: BaseModel]:
    data: T
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached: bool = False


class LLMProvider(Protocol):
    """Modular protocol implemented by GeminiLLMProvider and test doubles."""

    def generate_structured(
        self,
        *,
        prompt: str,
        response_model: type[T],
        system_instruction: str = "",
        cache_dir: Path | None = None,
        temperature: float = 0.4,
    ) -> LLMResponse[T]: ...
