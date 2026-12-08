"""Abstract LLM provider interface with Pydantic-validated structured output."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL | re.IGNORECASE)


class LLMProviderError(RuntimeError):
    """Raised when an LLM provider call fails (network, auth, or API error)."""


class LLMStructuredOutputError(LLMProviderError):
    """Raised when structured output fails Pydantic validation after retries."""

    def __init__(self, message: str, prompt: str, last_response: str) -> None:
        super().__init__(message)
        self.prompt = prompt
        self.last_response = last_response


@dataclass(slots=True)
class LLMResponse:
    """Normalized response returned by every LLM provider."""

    content: str
    model: str
    provider: str
    raw: dict[str, Any] = field(default_factory=dict)
    usage: dict[str, int] = field(default_factory=dict)


def strip_json_fences(text: str) -> str:
    """Remove surrounding markdown code fences if present."""
    cleaned = text.strip()
    match = _CODE_FENCE_RE.match(cleaned)
    if match:
        return match.group(1).strip()
    return cleaned


class BaseLLMProvider(ABC):
    """Swappable LLM provider interface."""

    name: str = "base"
    model: str = "unknown"

    @abstractmethod
    def complete(
        self,
        prompt: str,
        system: str | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        """Execute a single completion request and return normalized text."""

    def complete_structured(
        self,
        prompt: str,
        response_model: type[T],
        system: str | None = None,
        temperature: float = 0.0,
        max_retries: int = 1,
    ) -> tuple[T, str, str]:
        """Validate LLM JSON output against a Pydantic model, retrying on failure.

        Returns `(validated_model, prompt_used, raw_response_text)`.
        """
        current_prompt = prompt
        last_raw = ""
        last_error = ""

        for attempt in range(max_retries + 1):
            resp = self.complete(current_prompt, system=system, temperature=temperature)
            last_raw = resp.content
            candidate = strip_json_fences(last_raw)
            try:
                parsed = response_model.model_validate_json(candidate)
                return parsed, current_prompt, last_raw
            except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                last_error = str(exc)
                if attempt < max_retries:
                    current_prompt = (
                        f"{prompt}\n\n"
                        f"Your previous output was invalid JSON or failed schema validation:\n"
                        f"{last_error}\n"
                        f"Return ONLY valid JSON matching the required schema."
                    )

        raise LLMStructuredOutputError(
            message=f"Failed to validate {response_model.__name__} after {max_retries + 1} attempts: {last_error}",
            prompt=current_prompt,
            last_response=last_raw,
        )
