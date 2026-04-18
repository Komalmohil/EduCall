"""Base LLM provider interface."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, AsyncGenerator


@dataclass
class Message:
    """A message in a conversation."""
    role: str  # "system", "user", "assistant", "tool"
    content: str
    name: Optional[str] = None
    tool_calls: Optional[List[Dict]] = None
    tool_call_id: Optional[str] = None


@dataclass
class ToolDefinition:
    """Definition of a tool/function the LLM can call."""
    name: str
    description: str
    parameters: Dict[str, Any]


@dataclass
class ToolCall:
    """A tool call from the LLM."""
    id: str
    name: str
    arguments: Dict[str, Any]


@dataclass
class LLMResponse:
    """Response from an LLM."""
    content: str
    tool_calls: Optional[List[ToolCall]] = None
    finish_reason: str = "stop"
    usage: Optional[Dict[str, int]] = None
    model: Optional[str] = None


class LLMProvider(ABC):
    """Abstract base class for LLM providers.
    
    This abstraction allows swapping between different LLM providers
    (OpenAI, Anthropic, open-source models) without changing application code.
    """

    @abstractmethod
    async def generate(
        self,
        messages: List[Message],
        tools: Optional[List[ToolDefinition]] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> LLMResponse:
        """
        Generate a response from the LLM.
        
        Args:
            messages: List of conversation messages
            tools: Optional list of tools the LLM can call
            temperature: Sampling temperature (0-2)
            max_tokens: Maximum tokens in response
            
        Returns:
            LLMResponse with generated content
        """
        pass

    @abstractmethod
    async def stream(
        self,
        messages: List[Message],
        tools: Optional[List[ToolDefinition]] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> AsyncGenerator[str, None]:
        """
        Stream a response from the LLM.
        
        Args:
            messages: List of conversation messages
            tools: Optional list of tools the LLM can call
            temperature: Sampling temperature (0-2)
            max_tokens: Maximum tokens in response
            
        Yields:
            Content chunks as they're generated
        """
        pass

    @abstractmethod
    async def embed(
        self,
        texts: List[str],
        **kwargs,
    ) -> List[List[float]]:
        """
        Generate embeddings for the given texts.
        
        Args:
            texts: List of texts to embed
            
        Returns:
            List of embedding vectors
        """
        pass

    async def tool_call(
        self,
        messages: List[Message],
        tools: List[ToolDefinition],
        temperature: float = 0.3,
        **kwargs,
    ) -> LLMResponse:
        """
        Generate a response with tool calling.
        
        This is a convenience method that forces tool usage.
        Default implementation just calls generate with tools.
        """
        return await self.generate(
            messages=messages,
            tools=tools,
            temperature=temperature,
            **kwargs,
        )

    @abstractmethod
    def count_tokens(self, text: str) -> int:
        """
        Count the number of tokens in a text.
        
        Args:
            text: Text to count tokens for
            
        Returns:
            Number of tokens
        """
        pass
