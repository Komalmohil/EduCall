/**
 * Browser-based voice call using Web Audio API and WebSocket.
 * 
 * This handles:
 * 1. Capturing audio from microphone
 * 2. Sending audio to backend for STT (Deepgram)
 * 3. Receiving AI responses as audio (ElevenLabs TTS)
 * 4. Playing audio back to user
 */

export interface BrowserVoiceState {
  status: 'idle' | 'connecting' | 'connected' | 'speaking' | 'listening' | 'error' | 'ended'
  isMuted: boolean
  transcript: string
  aiResponse: string
  error?: string
}

type StateChangeHandler = (state: BrowserVoiceState) => void

export class BrowserVoiceClient {
  private ws: WebSocket | null = null
  private mediaRecorder: MediaRecorder | null = null
  private audioContext: AudioContext | null = null
  private stream: MediaStream | null = null
  private onStateChange: StateChangeHandler | null = null
  private sessionId: string
  private isRecording = false
  private audioQueue: ArrayBuffer[] = []
  private isPlayingAudio = false
  private _aiResponseBuffer = ''

  constructor(sessionId: string) {
    this.sessionId = sessionId
  }

  setStateChangeHandler(handler: StateChangeHandler) {
    this.onStateChange = handler
  }

  private updateState(partialState: Partial<BrowserVoiceState>) {
    if (this.onStateChange) {
      this.onStateChange({
        status: 'idle',
        isMuted: false,
        transcript: '',
        aiResponse: '',
        ...partialState,
      } as BrowserVoiceState)
    }
  }

  async connect(): Promise<void> {
    this.updateState({ status: 'connecting' })

    try {
      // Get microphone access
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          sampleRate: 16000,
        },
      })

      // Create audio context
      this.audioContext = new AudioContext({ sampleRate: 16000 })

      // Connect WebSocket to voice endpoint
      const wsUrl = process.env.NEXT_PUBLIC_WS_URL || 'ws://localhost:8000'
      this.ws = new WebSocket(`${wsUrl}/ws/browser-voice/${this.sessionId}`)

      this.ws.onopen = () => {
        console.log('Voice WebSocket connected')
        this.updateState({ status: 'connected' })
        this.startRecording()
      }

      this.ws.onmessage = async (event) => {
        await this.handleMessage(event)
      }

      this.ws.onerror = (error) => {
        console.error('Voice WebSocket error:', error)
        this.updateState({ status: 'error', error: 'Connection failed' })
      }

      this.ws.onclose = () => {
        console.log('Voice WebSocket closed')
        this.stopRecording()
        this.updateState({ status: 'ended' })
      }

    } catch (error) {
      console.error('Failed to connect:', error)
      this.updateState({
        status: 'error',
        error: error instanceof Error ? error.message : 'Failed to access microphone',
      })
      throw error
    }
  }

  private async handleMessage(event: MessageEvent) {
    try {
      if (event.data instanceof Blob) {
        // Audio data from TTS
        const arrayBuffer = await event.data.arrayBuffer()
        this.audioQueue.push(arrayBuffer)
        this.playNextAudio()
      } else {
        const data = JSON.parse(event.data)
        
        if (data.type === 'transcript') {
          // User's speech transcript
          this.updateState({
            status: 'listening',
            transcript: data.text,
            isMuted: false,
          })
        } else if (data.type === 'ai_response') {
          // AI text response (full or final)
          this._aiResponseBuffer = data.text || ''
          this.updateState({
            status: 'speaking',
            aiResponse: this._aiResponseBuffer,
            isMuted: false,
          })
        } else if (data.type === 'ai_response_chunk') {
          // Streamed chunk – append so UI shows answer as it’s generated
          this._aiResponseBuffer += data.text || ''
          this.updateState({
            status: 'speaking',
            aiResponse: this._aiResponseBuffer,
            isMuted: false,
          })
        } else if (data.type === 'ai_thinking') {
          this._aiResponseBuffer = ''
          this.updateState({ status: 'connected', aiResponse: '' })
        } else if (data.type === 'ai_speaking') {
          this.updateState({ status: 'speaking' })
        } else if (data.type === 'ai_done') {
          this.updateState({ status: 'listening' })
        } else if (data.type === 'error') {
          this.updateState({ status: 'error', error: data.message })
        }
      }
    } catch (error) {
      console.error('Error handling message:', error)
    }
  }

  private async playNextAudio() {
    if (this.isPlayingAudio || this.audioQueue.length === 0) return
    
    this.isPlayingAudio = true
    const arrayBuffer = this.audioQueue.shift()!
    
    try {
      if (!this.audioContext) {
        this.audioContext = new AudioContext()
      }
      
      const audioBuffer = await this.audioContext.decodeAudioData(arrayBuffer)
      const source = this.audioContext.createBufferSource()
      source.buffer = audioBuffer
      source.connect(this.audioContext.destination)
      
      source.onended = () => {
        this.isPlayingAudio = false
        this.playNextAudio()
      }
      
      source.start()
    } catch (error) {
      console.error('Error playing audio:', error)
      this.isPlayingAudio = false
      this.playNextAudio()
    }
  }

  private startRecording() {
    if (!this.stream || this.isRecording) return

    try {
      // Use MediaRecorder to capture audio
      this.mediaRecorder = new MediaRecorder(this.stream, {
        mimeType: 'audio/webm;codecs=opus',
      })

      this.mediaRecorder.ondataavailable = (event) => {
        if (event.data.size > 0 && this.ws?.readyState === WebSocket.OPEN) {
          // Send audio chunk to server
          this.ws.send(event.data)
        }
      }

      // Record in small chunks for real-time processing
      this.mediaRecorder.start(250) // 250ms chunks
      this.isRecording = true
      this.updateState({ status: 'listening' })
      
    } catch (error) {
      console.error('Failed to start recording:', error)
    }
  }

  private stopRecording() {
    if (this.mediaRecorder && this.isRecording) {
      this.mediaRecorder.stop()
      this.isRecording = false
    }
  }

  toggleMute(): boolean {
    if (!this.stream) return false

    const audioTrack = this.stream.getAudioTracks()[0]
    if (audioTrack) {
      audioTrack.enabled = !audioTrack.enabled
      const isMuted = !audioTrack.enabled
      this.updateState({ isMuted })
      return isMuted
    }
    return false
  }

  async disconnect(): Promise<void> {
    this.stopRecording()

    if (this.stream) {
      this.stream.getTracks().forEach(track => track.stop())
      this.stream = null
    }

    if (this.audioContext) {
      await this.audioContext.close()
      this.audioContext = null
    }

    if (this.ws) {
      this.ws.close()
      this.ws = null
    }

    this.updateState({ status: 'idle' })
  }
}
