"""AI Provider adapters. Only the deterministic mock exists; hosted providers plug in through
`app.services.ai_service.HOSTED_PROVIDERS` (see `ai_base` for the adapter contract)."""

from app.providers.ai_base import AIProvider, AIProviderError, AIProviderTimeout
from app.providers.ai_mock import MockAIProvider

__all__ = ["AIProvider", "AIProviderError", "AIProviderTimeout", "MockAIProvider"]
