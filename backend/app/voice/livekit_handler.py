"""LiveKit WebRTC integration for voice calls."""

import asyncio
from typing import Optional, Callable, Dict, Any
import json

from livekit import api, rtc

from app.config import settings
from app.voice.pipeline import VoicePipeline, VoiceConfig
from app.core.orchestrator import ConversationOrchestrator


async def generate_room_token(
    room_name: str,
    participant_name: str,
    is_publisher: bool = True,
) -> str:
    """
    Generate a LiveKit room token for a participant.
    
    Args:
        room_name: Name of the room
        participant_name: Name of the participant
        is_publisher: Whether the participant can publish audio/video
        
    Returns:
        JWT token string
    """
    token = api.AccessToken(
        settings.livekit_api_key,
        settings.livekit_api_secret,
    )
    
    token.with_identity(participant_name)
    token.with_name(participant_name)
    
    grant = api.VideoGrants(
        room_join=True,
        room=room_name,
        can_publish=is_publisher,
        can_subscribe=True,
    )
    token.with_grants(grant)
    
    return token.to_jwt()


class LiveKitVoiceAgent:
    """
    LiveKit-based voice agent that handles WebRTC voice calls.
    
    This agent:
    1. Connects to a LiveKit room
    2. Receives audio from users
    3. Processes through the voice pipeline
    4. Publishes AI audio responses
    """

    def __init__(
        self,
        room_name: str,
        orchestrator: ConversationOrchestrator,
        voice_config: Optional[VoiceConfig] = None,
    ):
        self.room_name = room_name
        self.orchestrator = orchestrator
        self.voice_config = voice_config or VoiceConfig()
        
        self.room: Optional[rtc.Room] = None
        self.audio_source: Optional[rtc.AudioSource] = None
        self.audio_track: Optional[rtc.LocalAudioTrack] = None
        
        self.pipeline: Optional[VoicePipeline] = None
        self._running = False

    async def connect(self):
        """Connect to the LiveKit room as the AI agent."""
        # Generate agent token
        token = await generate_room_token(
            room_name=self.room_name,
            participant_name="AI Agent",
            is_publisher=True,
        )
        
        # Create room
        self.room = rtc.Room()
        
        # Set up event handlers
        self.room.on("participant_connected", self._on_participant_connected)
        self.room.on("participant_disconnected", self._on_participant_disconnected)
        self.room.on("track_subscribed", self._on_track_subscribed)
        
        # Connect to room
        await self.room.connect(
            settings.livekit_url,
            token,
        )
        
        # Create audio source for publishing
        self.audio_source = rtc.AudioSource(
            sample_rate=self.voice_config.sample_rate,
            num_channels=self.voice_config.channels,
        )
        
        self.audio_track = rtc.LocalAudioTrack.create_audio_track(
            "ai-voice",
            self.audio_source,
        )
        
        # Publish audio track
        await self.room.local_participant.publish_track(self.audio_track)
        
        # Initialize voice pipeline
        self.pipeline = VoicePipeline(
            orchestrator=self.orchestrator,
            config=self.voice_config,
            on_audio=self._on_audio_output,
        )
        
        self._running = True

    async def disconnect(self):
        """Disconnect from the room."""
        self._running = False
        
        if self.room:
            await self.room.disconnect()
            self.room = None

    async def _on_participant_connected(self, participant: rtc.RemoteParticipant):
        """Handle new participant joining."""
        print(f"Participant connected: {participant.identity}")
        
        # Send greeting (from bot's prompt panel or default)
        if self.pipeline and self.orchestrator:
            greeting = await self.orchestrator.get_greeting_text()
            await self.pipeline.speak_text(greeting)

    async def _on_participant_disconnected(self, participant: rtc.RemoteParticipant):
        """Handle participant leaving."""
        print(f"Participant disconnected: {participant.identity}")
        
        # Check if room is empty
        if self.room and len(self.room.remote_participants) == 0:
            await self.disconnect()

    async def _on_track_subscribed(
        self,
        track: rtc.Track,
        publication: rtc.RemoteTrackPublication,
        participant: rtc.RemoteParticipant,
    ):
        """Handle subscribed track (user's audio)."""
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            audio_stream = rtc.AudioStream(track)
            
            # Process audio through pipeline
            asyncio.create_task(self._process_audio_stream(audio_stream))

    async def _process_audio_stream(self, audio_stream: rtc.AudioStream):
        """Process incoming audio stream."""
        if not self.pipeline:
            return
        
        async def audio_generator():
            async for frame in audio_stream:
                if not self._running:
                    break
                # Convert audio frame to bytes
                yield frame.data.tobytes()
        
        await self.pipeline.process_audio_stream(audio_generator())

    async def _on_audio_output(self, audio_chunk: bytes):
        """Handle audio output from TTS."""
        if not self.audio_source or not self._running:
            return
        
        # Convert bytes to audio frame and publish
        # Note: This is simplified - in production, you'd need proper
        # audio format conversion (MP3 -> PCM)
        try:
            import numpy as np
            
            # Assuming MP3 input, would need to decode
            # For now, this is a placeholder
            audio_data = np.frombuffer(audio_chunk, dtype=np.int16)
            
            frame = rtc.AudioFrame(
                data=audio_data.tobytes(),
                sample_rate=self.voice_config.sample_rate,
                num_channels=self.voice_config.channels,
                samples_per_channel=len(audio_data) // self.voice_config.channels,
            )
            
            await self.audio_source.capture_frame(frame)
        except Exception as e:
            print(f"Error publishing audio: {e}")


async def create_voice_room(
    session_id: str,
    orchestrator: ConversationOrchestrator,
) -> Dict[str, Any]:
    """
    Create a voice room and return connection details.
    
    Args:
        session_id: Conversation session ID
        orchestrator: The conversation orchestrator
        
    Returns:
        Room details including user token
    """
    room_name = f"voice_{session_id}"
    
    # Create agent and connect
    agent = LiveKitVoiceAgent(
        room_name=room_name,
        orchestrator=orchestrator,
    )
    await agent.connect()
    
    # Generate user token
    user_token = await generate_room_token(
        room_name=room_name,
        participant_name=f"user_{session_id}",
        is_publisher=True,
    )
    
    return {
        "room_name": room_name,
        "token": user_token,
        "livekit_url": settings.livekit_url,
    }
