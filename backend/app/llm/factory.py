"""LLM provider factory for swappable providers."""

from typing import Optional
from functools import lru_cache

from app.llm.base import LLMProvider
from app.llm.openai_provider import OpenAIProvider
from app.config import settings


class LLMProviderType:
    """Supported LLM provider types."""
    OPENAI = "openai"
    # Future providers:
    # ANTHROPIC = "anthropic"
    # OLLAMA = "ollama"
    # TOGETHER = "together"


def create_llm_provider(
    provider_type: str = LLMProviderType.OPENAI,
    **kwargs,
) -> LLMProvider:
    """
    Create an LLM provider instance.
    
    Args:
        provider_type: Type of provider to create
        **kwargs: Provider-specific configuration
        
    Returns:
        LLMProvider instance
    
    This factory allows swapping LLM providers without changing application code.
    To switch providers:
    1. Add new provider implementation (e.g., AnthropicProvider)
    2. Add provider type constant
    3. Add case to this factory
    4. Update environment variable
    """
    if provider_type == LLMProviderType.OPENAI:
        return OpenAIProvider(**kwargs)
    
    # Add more providers here:
    # elif provider_type == LLMProviderType.ANTHROPIC:
    #     from app.llm.anthropic_provider import AnthropicProvider
    #     return AnthropicProvider(**kwargs)
    
    else:
        raise ValueError(f"Unknown LLM provider type: {provider_type}")


@lru_cache()
def get_llm_provider() -> LLMProvider:
    """
    Get the configured LLM provider (cached).
    
    Provider is configured via environment variables.
    Default is OpenAI.
    """
    # Could read provider type from settings
    # provider_type = getattr(settings, 'llm_provider', LLMProviderType.OPENAI)
    provider_type = LLMProviderType.OPENAI
    
    return create_llm_provider(provider_type)


# Convenience function for direct import
def get_default_provider() -> LLMProvider:
    """Get the default LLM provider."""
    return get_llm_provider()
