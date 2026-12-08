"""Deterministic offline MockProvider for tests, benchmarks, and no-network demos."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.llm.base import BaseLLMProvider, LLMResponse

MockResponder = Callable[[str, str | None], str]


@dataclass
class MockProvider(BaseLLMProvider):
    """Deterministic LLM provider with queued/registered responses and call tracking."""

    name: str = "mock"
    model: str = "mock-deterministic-v1"
    queued_responses: list[str] = field(default_factory=list)
    responder: MockResponder | None = None
    call_count: int = 0
    call_log: list[dict[str, Any]] = field(default_factory=list)

    def queue_response(self, content: str) -> None:
        """Enqueue a deterministic raw response for the next completion call."""
        self.queued_responses.append(content)

    def reset_tracking(self) -> None:
        """Clear call count and call history."""
        self.call_count = 0
        self.call_log.clear()

    def complete(
        self,
        prompt: str,
        system: str | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        """Return a deterministic response without making network calls."""
        self.call_count += 1

        if self.queued_responses:
            content = self.queued_responses.pop(0)
        elif self.responder is not None:
            content = self.responder(prompt, system)
        else:
            content = self._default_response(prompt, system)

        self.call_log.append(
            {
                "prompt": prompt,
                "system": system,
                "temperature": temperature,
                "response": content,
            }
        )
        return LLMResponse(
            content=content,
            model=self.model,
            provider=self.name,
            raw={"mock": True},
            usage={"prompt_tokens": len(prompt.split()), "completion_tokens": len(content.split())},
        )

    def _default_response(self, prompt: str, system: str | None) -> str:
        """Produce deterministic structured JSON for adjudication, extraction, or query tasks."""
        combined = f"{system or ''}\n{prompt}".lower()

        if "adjudicator" in combined or "target_memory_id" in combined:
            target_id = self._extract_first_id(prompt, "mem_")
            return json.dumps(
                {
                    "action": "DISPUTED",
                    "reason": "Mock adjudicator flagged ambiguous conflict for review.",
                    "confidence": 0.65,
                    "target_memory_id": target_id,
                }
            )

        if "extract" in combined and "subject" in combined and "attribute" in combined:
            return json.dumps(
                {
                    "subject": "Unknown Entity",
                    "attribute": "statement",
                    "value": prompt.strip()[:200],
                    "context": {},
                    "inferred_dependencies": [],
                }
            )

        return json.dumps({"status": "ok", "note": "MockProvider deterministic response"})

    @staticmethod
    def _extract_first_id(text: str, prefix: str) -> str | None:
        match = re.search(rf"\b({re.escape(prefix)}[a-zA-Z0-9_-]+)\b", text)
        return match.group(1) if match else None
