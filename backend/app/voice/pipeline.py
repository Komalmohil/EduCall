"""Voice processing pipeline."""

import asyncio
from typing import Optional, Callable, Dict, Any
from dataclasses import dataclass

from app.voice.stt import SpeechToText, STTProvider
from app.voice.tts import TextToSpeech, TTSProvider
from app.core.orchestrator import ConversationOrchestrator
from app.config import settings


@dataclass
class VoiceConfig:
    """Voice pipeline configuration."""
    stt_provider: str = "deepgram"
    tts_provider: str = "elevenlabs"
    voice_id: Optional[str] = None
    sample_rate: int = 16000
    channels: int = 1
    interrupt_threshold_ms: int = 500


class VoicePipeline:
    """
    Real-time voice processing pipeline.
    
    Flow:
    1. Receive audio from client (via LiveKit/WebRTC)
    2. Stream to STT for transcription
    3. Pass transcript to ConversationOrchestrator
    4. Get AI response text
    5. Convert to speech via TTS
    6. Stream audio back to client
    """

    def __init__(
        self,
        orchestrator: ConversationOrchestrator,
        config: Optional[VoiceConfig] = None,
        on_transcript: Optional[Callable[[str, bool], Any]] = None,
        on_audio: Optional[Callable[[bytes], Any]] = None,
    ):
        self.orchestrator = orchestrator
        self.config = config or VoiceConfig()
        self.on_transcript = on_transcript
        self.on_audio = on_audio
        
        self.stt: STTProvider = SpeechToText.create(self.config.stt_provider)
        self.tts: TTSProvider = TextToSpeech.create(self.config.tts_provider)
        
        self.is_speaking = False
        self.is_listening = True
        self.current_utterance = ""
        self._audio_queue: asyncio.Queue = asyncio.Queue()

    async def process_audio_stream(self, audio_stream):
        """
        Process incoming audio stream.
        
        Args:
            audio_stream: Async generator of audio chunks
        """
        async for transcript in self.stt.transcribe_stream(audio_stream):
            text = transcript.get("text", "")
            is_final = transcript.get("is_final", False)
            
            # Notify about transcript
            if self.on_transcript:
                await self.on_transcript(text, is_final)
            
            # Accumulate utterance
            if is_final:
                self.current_utterance = text
                
                # Check for interruption
                if self.is_speaking:
                    await self._handle_interruption()
                else:
                    # Process complete utterance
                    await self._process_utterance(text)

    async def _process_utterance(self, text: str):
        """Process a complete user utterance."""
        if not text.strip():
            return
        
        self.is_listening = False
        
        # Get AI response
        response = await self.orchestrator.process_user_message(text)
        
        # Synthesize and stream audio
        await self._speak(response)
        
        self.is_listening = True
        self.current_utterance = ""

    async def _speak(self, text: str):
        """Convert text to speech and stream it."""
        if not text:
            return
        
        self.is_speaking = True
        
        try:
            # Stream TTS audio
            async for audio_chunk in self.tts.synthesize_stream(
                text,
                voice=self.config.voice_id,
            ):
                if not self.is_speaking:
                    # Interrupted
                    break
                
                if self.on_audio:
                    await self.on_audio(audio_chunk)
        finally:
            self.is_speaking = False

    async def _handle_interruption(self):
        """Handle user interruption during AI speech."""
        self.is_speaking = False
        
        # Wait for interruption to settle
        await asyncio.sleep(self.config.interrupt_threshold_ms / 1000)
        
        # Process the interrupting utterance
        if self.current_utterance:
            await self._process_utterance(self.current_utterance)

    async def speak_text(self, text: str):
        """Manually speak a text response."""
        await self._speak(text)

    def stop_speaking(self):
        """Stop current speech output."""
        self.is_speaking = False

    def mute(self):
        """Mute the microphone (stop processing audio)."""
        self.is_listening = False

    def unmute(self):
        """Unmute the microphone."""
        self.is_listening = True
