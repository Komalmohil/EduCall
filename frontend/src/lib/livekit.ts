import { Room, RoomEvent, Track, LocalParticipant, RemoteParticipant } from 'livekit-client'

export interface VoiceCallState {
  status: 'idle' | 'connecting' | 'connected' | 'disconnected' | 'error'
  isMuted: boolean
  isSpeaking: boolean
  error?: string
}

export class LiveKitClient {
  private room: Room | null = null
  private onStateChange: ((state: VoiceCallState) => void) | null = null

  constructor() {}

  setStateChangeHandler(handler: (state: VoiceCallState) => void) {
    this.onStateChange = handler
  }

  async connect(
    serverUrl: string,
    token: string,
    roomName: string
  ): Promise<void> {
    this.updateState({ status: 'connecting', isMuted: false, isSpeaking: false })

    try {
      this.room = new Room()

      // Set up event handlers
      this.room.on(RoomEvent.Connected, () => {
        console.log('Connected to room')
        this.updateState({ status: 'connected', isMuted: false, isSpeaking: false })
      })

      this.room.on(RoomEvent.Disconnected, () => {
        console.log('Disconnected from room')
        this.updateState({ status: 'disconnected', isMuted: false, isSpeaking: false })
      })

      this.room.on(RoomEvent.TrackSubscribed, (track, publication, participant) => {
        if (track.kind === Track.Kind.Audio) {
          const audioElement = track.attach()
          document.body.appendChild(audioElement)
        }
      })

      this.room.on(RoomEvent.TrackUnsubscribed, (track) => {
        track.detach().forEach(el => el.remove())
      })

      this.room.on(RoomEvent.ActiveSpeakersChanged, (speakers) => {
        const aiSpeaking = speakers.some(s => s.identity === 'EduCall Assistant' || s.identity === 'AI Agent')
        this.updateState({ 
          status: 'connected', 
          isMuted: this.room?.localParticipant?.isMicrophoneEnabled === false,
          isSpeaking: aiSpeaking 
        })
      })

      // Connect to room
      await this.room.connect(serverUrl, token)

      // Enable microphone
      await this.room.localParticipant.setMicrophoneEnabled(true)

    } catch (error) {
      console.error('Failed to connect to room:', error)
      this.updateState({ 
        status: 'error', 
        isMuted: false, 
        isSpeaking: false,
        error: error instanceof Error ? error.message : 'Connection failed'
      })
      throw error
    }
  }

  async disconnect(): Promise<void> {
    if (this.room) {
      await this.room.disconnect()
      this.room = null
    }
    this.updateState({ status: 'idle', isMuted: false, isSpeaking: false })
  }

  async toggleMute(): Promise<boolean> {
    if (!this.room) return false

    const enabled = this.room.localParticipant.isMicrophoneEnabled
    await this.room.localParticipant.setMicrophoneEnabled(!enabled)
    
    this.updateState({
      status: 'connected',
      isMuted: !enabled === false,
      isSpeaking: false
    })
    
    return !enabled === false
  }

  isConnected(): boolean {
    return this.room?.state === 'connected'
  }

  private updateState(state: VoiceCallState) {
    if (this.onStateChange) {
      this.onStateChange(state)
    }
  }
}

export async function requestVoiceToken(sessionId: string): Promise<{
  token: string
  room: string
  livekit_url: string
}> {
  const wsUrl = process.env.NEXT_PUBLIC_WS_URL || 'ws://localhost:8000'
  
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(`${wsUrl}/ws/voice/${sessionId}`)
    
    ws.onopen = () => {
      ws.send(JSON.stringify({ type: 'request_token', name: 'User' }))
    }
    
    ws.onmessage = (event) => {
      const data = JSON.parse(event.data)
      if (data.type === 'token') {
        resolve({
          token: data.token,
          room: data.room,
          livekit_url: data.livekit_url,
        })
        ws.close()
      } else if (data.type === 'error') {
        reject(new Error(data.content))
        ws.close()
      }
    }
    
    ws.onerror = (error) => {
      reject(error)
    }
  })
}
