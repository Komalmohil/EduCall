"""Speech-to-Text (STT) implementations."""

from abc import ABC, abstractmethod
from typing import AsyncGenerator, Optional
import asyncio

from app.config import settings


class STTProvider(ABC):
    """Abstract base class for STT providers."""

    @abstractmethod
    async def transcribe_stream(
        self,
        audio_stream: AsyncGenerator[bytes, None],
    ) -> AsyncGenerator[dict, None]:
        """
        Transcribe streaming audio.
        
        Args:
            audio_stream: Async generator of audio chunks
            
        Yields:
            Transcript chunks with is_final flag
        """
        pass

    @abstractmethod
    async def transcribe_file(self, audio_data: bytes) -> str:
        """
        Transcribe a complete audio file.
        
        Args:
            audio_data: Complete audio data
            
        Returns:
            Full transcript text
        """
        pass


class DeepgramSTT(STTProvider):
    """Deepgram STT implementation."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or settings.deepgram_api_key
        
    async def transcribe_stream(
        self,
        audio_stream: AsyncGenerator[bytes, None],
    ) -> AsyncGenerator[dict, None]:
        """Stream audio to Deepgram and yield transcripts."""
        if not self.api_key:
            raise ValueError("Deepgram API key not configured")
        
        from deepgram import (
            DeepgramClient,
            LiveTranscriptionEvents,
            LiveOptions,
        )
        
        deepgram = DeepgramClient(self.api_key)
        
        # Create live transcription connection
        connection = deepgram.listen.asynclive.v("1")
        
        transcript_queue = asyncio.Queue()
        
        async def on_message(self, result, **kwargs):
            transcript = result.channel.alternatives[0].transcript
            if transcript:
                await transcript_queue.put({
                    "text": transcript,
                    "is_final": result.is_final,
                    "confidence": result.channel.alternatives[0].confidence,
                })
        
        connection.on(LiveTranscriptionEvents.Transcript, on_message)
        
        # Configure options
        options = LiveOptions(
            model="nova-2",
            language="en",
            smart_format=True,
            interim_results=True,
            utterance_end_ms=1000,
            vad_events=True,
        )
        
        # Start connection
        await connection.start(options)
        
        # Send audio chunks
        async for chunk in audio_stream:
            await connection.send(chunk)
            
            # Check for transcripts
            while not transcript_queue.empty():
                yield await transcript_queue.get()
        
        # Close connection
        await connection.finish()

    async def transcribe_file(self, audio_data: bytes) -> str:
        """Transcribe a complete audio file."""
        if not self.api_key:
            raise ValueError("Deepgram API key not configured")
        
        from deepgram import DeepgramClient, PrerecordedOptions
        
        deepgram = DeepgramClient(self.api_key)
        
        options = PrerecordedOptions(
            model="nova-2",
            language="en",
            smart_format=True,
        )
        
        response = await deepgram.listen.asyncprerecorded.v("1").transcribe_file(
            {"buffer": audio_data, "mimetype": "audio/wav"},
            options,
        )
        
        return response.results.channels[0].alternatives[0].transcript


class OpenAIWhisperSTT(STTProvider):
    """OpenAI Whisper STT implementation (file-based only)."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or settings.openai_api_key

    async def transcribe_stream(
        self,
        audio_stream: AsyncGenerator[bytes, None],
    ) -> AsyncGenerator[dict, None]:
        """
        Whisper doesn't support streaming, so we buffer and transcribe.
        """
        # Buffer audio chunks
        audio_buffer = bytearray()
        
        async for chunk in audio_stream:
            audio_buffer.extend(chunk)
            
            # Transcribe every ~1 second of audio (assuming 16kHz, 16-bit)
            if len(audio_buffer) >= 32000:  # ~1 second
                transcript = await self.transcribe_file(bytes(audio_buffer))
                audio_buffer.clear()
                
                yield {
                    "text": transcript,
                    "is_final": True,
                    "confidence": 1.0,
                }

    async def transcribe_file(self, audio_data: bytes) -> str:
        """Transcribe using OpenAI Whisper."""
        from openai import AsyncOpenAI
        import io
        
        client = AsyncOpenAI(api_key=self.api_key)
        
        # Create a file-like object
        audio_file = io.BytesIO(audio_data)
        audio_file.name = "audio.wav"
        
        response = await client.audio.transcriptions.create(
            model=settings.openai_stt_model,
            file=audio_file,
        )
        
        return response.text


class SpeechToText:
    """Factory for STT providers."""

    @staticmethod
    def create(provider: str = "deepgram") -> STTProvider:
        """Create an STT provider."""
        if provider == "deepgram":
            return DeepgramSTT()
        elif provider == "whisper":
            return OpenAIWhisperSTT()
        else:
            raise ValueError(f"Unknown STT provider: {provider}")
