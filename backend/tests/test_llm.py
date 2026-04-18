"""Tests for LLM abstraction layer."""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from app.llm.base import Message, LLMResponse, ToolDefinition
from app.llm.factory import get_llm_provider, create_llm_provider, LLMProviderType


def test_create_openai_provider():
    """Test creating OpenAI provider."""
    with patch('app.llm.openai_provider.AsyncOpenAI'):
        provider = create_llm_provider(LLMProviderType.OPENAI)
        assert provider is not None


def test_invalid_provider_type():
    """Test invalid provider type raises error."""
    with pytest.raises(ValueError):
        create_llm_provider("invalid_provider")


def test_message_creation():
    """Test Message dataclass."""
    msg = Message(role="user", content="Hello")
    assert msg.role == "user"
    assert msg.content == "Hello"
    assert msg.name is None


def test_llm_response():
    """Test LLMResponse dataclass."""
    response = LLMResponse(
        content="Hello, how can I help?",
        finish_reason="stop",
    )
    assert response.content == "Hello, how can I help?"
    assert response.tool_calls is None


def test_tool_definition():
    """Test ToolDefinition dataclass."""
    tool = ToolDefinition(
        name="search",
        description="Search the knowledge base",
        parameters={"type": "object", "properties": {}},
    )
    assert tool.name == "search"
    assert tool.description == "Search the knowledge base"


@pytest.mark.asyncio
async def test_provider_generate():
    """Test provider generate method."""
    with patch('app.llm.openai_provider.AsyncOpenAI') as mock_client:
        # Mock the completion response
        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message.content = "Test response"
        mock_response.choices[0].message.tool_calls = None
        mock_response.choices[0].finish_reason = "stop"
        mock_response.usage = MagicMock()
        mock_response.usage.prompt_tokens = 10
        mock_response.usage.completion_tokens = 5
        mock_response.usage.total_tokens = 15
        mock_response.model = "gpt-4"
        
        mock_instance = MagicMock()
        mock_instance.chat.completions.create = AsyncMock(return_value=mock_response)
        mock_client.return_value = mock_instance
        
        provider = create_llm_provider(LLMProviderType.OPENAI)
        
        messages = [Message(role="user", content="Hello")]
        response = await provider.generate(messages)
        
        assert response.content == "Test response"
        assert response.finish_reason == "stop"
