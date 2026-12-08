"""LLM provider factory and exports."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.llm.anthropic import AnthropicProvider
from app.llm.base import (
    BaseLLMProvider,
    LLMProviderError,
    LLMResponse,
    LLMStructuredOutputError,
)
from app.llm.mock import MockProvider
from app.llm.openai import OpenAIProvider


def get_llm_provider(settings: Settings | None = None) -> BaseLLMProvider:
    """Instantiate the configured LLM provider."""
    cfg = settings or get_settings()
    if cfg.llm_provider == "anthropic":
        return AnthropicProvider(api_key=cfg.anthropic_api_key, model=cfg.anthropic_model)
    if cfg.llm_provider == "openai":
        return OpenAIProvider(api_key=cfg.openai_api_key, model=cfg.openai_model)
    return MockProvider()


__all__ = [
    "AnthropicProvider",
    "BaseLLMProvider",
    "LLMProviderError",
    "LLMResponse",
    "LLMStructuredOutputError",
    "MockProvider",
    "OpenAIProvider",
    "get_llm_provider",
]
