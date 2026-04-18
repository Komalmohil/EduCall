"""Text-to-Speech (TTS) implementations."""

from abc import ABC, abstractmethod
from typing import AsyncGenerator, Optional
import io

from app.config import settings


class TTSProvider(ABC):
    """Abstract base class for TTS providers."""

    @abstractmethod
    async def synthesize(
        self,
        text: str,
        voice: Optional[str] = None,
    ) -> bytes:
        """
        Synthesize speech from text.
        
        Args:
            text: Text to synthesize
            voice: Voice ID/name
            
        Returns:
            Audio data (MP3 or WAV)
        """
        pass

    @abstractmethod
    async def synthesize_stream(
        self,
        text: str,
        voice: Optional[str] = None,
    ) -> AsyncGenerator[bytes, None]:
        """
        Stream synthesized speech.
        
        Args:
            text: Text to synthesize
            voice: Voice ID/name
            
        Yields:
            Audio chunks
        """
        pass


class ElevenLabsTTS(TTSProvider):
    """ElevenLabs TTS implementation."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or settings.elevenlabs_api_key
        self.default_voice = settings.elevenlabs_voice_id

    async def synthesize(
        self,
        text: str,
        voice: Optional[str] = None,
    ) -> bytes:
        """Synthesize speech using ElevenLabs."""
        if not self.api_key:
            raise ValueError("ElevenLabs API key not configured")
        
        import httpx
        
        voice_id = voice or self.default_voice
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                url,
                headers={
                    "xi-api-key": self.api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "text": text,
                    "model_id": "eleven_monolingual_v1",
                    "voice_settings": {
                        "stability": 0.5,
                        "similarity_boost": 0.75,
                    },
                },
            )
            response.raise_for_status()
            return response.content

    async def synthesize_stream(
        self,
        text: str,
        voice: Optional[str] = None,
    ) -> AsyncGenerator[bytes, None]:
        """Stream synthesized speech from ElevenLabs."""
        if not self.api_key:
            raise ValueError("ElevenLabs API key not configured")
        
        import httpx
        
        voice_id = voice or self.default_voice
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream"
        
        async with httpx.AsyncClient() as client:
            async with client.stream(
                "POST",
                url,
                headers={
                    "xi-api-key": self.api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "text": text,
                    "model_id": "eleven_monolingual_v1",
                    "voice_settings": {
                        "stability": 0.5,
                        "similarity_boost": 0.75,
                    },
                },
            ) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes():
                    yield chunk


class OpenAITTS(TTSProvider):
    """OpenAI TTS implementation."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or settings.openai_api_key
        self.default_voice = "nova"

    async def synthesize(
        self,
        text: str,
        voice: Optional[str] = None,
    ) -> bytes:
        """Synthesize speech using OpenAI TTS."""
        if not self.api_key:
            raise ValueError("OpenAI API key not configured")
        
        from openai import AsyncOpenAI
        
        client = AsyncOpenAI(api_key=self.api_key)
        
        response = await client.audio.speech.create(
            model=settings.openai_tts_model,
            voice=voice or self.default_voice,
            input=text,
            response_format="mp3",
        )
        
        return response.content

    async def synthesize_stream(
        self,
        text: str,
        voice: Optional[str] = None,
    ) -> AsyncGenerator[bytes, None]:
        """Stream synthesized speech from OpenAI."""
        if not self.api_key:
            raise ValueError("OpenAI API key not configured")
        
        from openai import AsyncOpenAI
        
        client = AsyncOpenAI(api_key=self.api_key)
        
        async with client.audio.speech.with_streaming_response.create(
            model=settings.openai_tts_model,
            voice=voice or self.default_voice,
            input=text,
            response_format="mp3",
        ) as response:
            async for chunk in response.iter_bytes():
                yield chunk


class TextToSpeech:
    """Factory for TTS providers."""

    @staticmethod
    def create(provider: str = "elevenlabs") -> TTSProvider:
        """Create a TTS provider."""
        if provider == "elevenlabs":
            return ElevenLabsTTS()
        elif provider == "openai":
            return OpenAITTS()
        else:
            raise ValueError(f"Unknown TTS provider: {provider}")
