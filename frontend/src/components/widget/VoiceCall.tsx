'use client'

import { useState, useEffect, useRef } from 'react'
import { Phone, PhoneOff, Mic, MicOff, Volume2, Loader2 } from 'lucide-react'
import { resolveWebSocketBase } from '@/lib/websocket'

interface VoiceCallProps {
  sessionId: string
  onEnd?: () => void
  /** When set (e.g. from embed), voice uses this bot's knowledge base. */
  botId?: string
  /** Same base as chat (e.g. embed `?ws=`); defaults to NEXT_PUBLIC_WS_URL. */
  wsUrlOverride?: string
}

interface VoiceState {
  status: 'idle' | 'connecting' | 'connected' | 'speaking' | 'listening' | 'thinking' | 'error' | 'ended'
  isMuted: boolean
  transcript: string
  aiResponse: string
  error?: string
}

export default function VoiceCall({ sessionId, onEnd, botId, wsUrlOverride }: VoiceCallProps) {
  const [state, setState] = useState<VoiceState>({
    status: 'idle',
    isMuted: false,
    transcript: '',
    aiResponse: '',
  })
  const [duration, setDuration] = useState(0)
  
  const wsRef = useRef<WebSocket | null>(null)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const audioContextRef = useRef<AudioContext | null>(null)
  const pcmSourceRef = useRef<MediaStreamAudioSourceNode | null>(null)
  const pcmProcessorRef = useRef<ScriptProcessorNode | null>(null)
  const recordContextRef = useRef<AudioContext | null>(null)
  const durationIntervalRef = useRef<NodeJS.Timeout | null>(null)
  const currentSourceRef = useRef<AudioBufferSourceNode | null>(null)
  const audioQueueRef = useRef<Blob[]>([])
  const isPlayingAudioRef = useRef(false)
  const connectingRef = useRef(false)
  const aiResponseBufferRef = useRef('')

  useEffect(() => {
    let cancelled = false
    const run = async () => {
      if (connectingRef.current) return
      connectingRef.current = true
      try {
        await startCall()
      } finally {
        if (!cancelled) connectingRef.current = false
      }
    }
    run()
    return () => {
      cancelled = true
      cleanup()
    }
  }, [sessionId, botId])

  useEffect(() => {
    if (state.status === 'connected' || state.status === 'listening' || state.status === 'speaking' || state.status === 'thinking') {
      if (!durationIntervalRef.current) {
        durationIntervalRef.current = setInterval(() => {
          setDuration(d => d + 1)
        }, 1000)
      }
    } else {
      if (durationIntervalRef.current) {
        clearInterval(durationIntervalRef.current)
        durationIntervalRef.current = null
      }
    }

    return () => {
      if (durationIntervalRef.current) {
        clearInterval(durationIntervalRef.current)
      }
    }
  }, [state.status])

  const cleanup = () => {
    if (durationIntervalRef.current) {
      clearInterval(durationIntervalRef.current)
    }
    if (pcmProcessorRef.current) {
      try { pcmProcessorRef.current.disconnect() } catch { /* ignore */ }
      pcmProcessorRef.current = null
    }
    if (pcmSourceRef.current) {
      try { pcmSourceRef.current.disconnect() } catch { /* ignore */ }
      pcmSourceRef.current = null
    }
    if (recordContextRef.current) {
      recordContextRef.current.close()
      recordContextRef.current = null
    }
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      mediaRecorderRef.current.stop()
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach(track => track.stop())
    }
    if (audioContextRef.current) {
      audioContextRef.current.close()
    }
    if (wsRef.current) {
      wsRef.current.close()
    }
    audioQueueRef.current = []
    const prev = currentSourceRef.current
    if (prev) {
      try { prev.stop() } catch { /* already stopped */ }
      currentSourceRef.current = null
    }
    isPlayingAudioRef.current = false
  }

  const startCall = async () => {
    try {
      setState(s => ({ ...s, status: 'connecting' }))

      // Close any existing voice connection so only one is active (prevents double voice/echo)
      if (wsRef.current) {
        try { wsRef.current.close() } catch { /* ignore */ }
        wsRef.current = null
      }

      // Get microphone access
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          sampleRate: 16000,
        },
      })
      streamRef.current = stream

      // Playback context (can be created with default sample rate)
      audioContextRef.current = new AudioContext()

      // Single WebSocket for voice (backend also enforces one connection per session)
      const base = resolveWebSocketBase(wsUrlOverride)
      const path = botId
        ? `${base}/ws/browser-voice/${sessionId}?bot_id=${encodeURIComponent(botId)}`
        : `${base}/ws/browser-voice/${sessionId}`
      const ws = new WebSocket(path)
      wsRef.current = ws

      ws.onopen = () => {
        console.log('Voice WebSocket connected')
        setState(s => ({ ...s, status: 'listening' }))
        startRecording(stream, ws)
      }

      ws.onmessage = async (event) => {
        if (event.data instanceof Blob) {
          // Audio chunk from streaming TTS - queue and play in sequence
          audioQueueRef.current.push(event.data)
          playNextInQueue()
        } else {
          const data = JSON.parse(event.data)
          handleMessage(data)
        }
      }

      ws.onerror = (error) => {
        console.error('Voice WebSocket error:', error)
        setState(s => ({ ...s, status: 'error', error: 'Connection failed' }))
      }

      ws.onclose = () => {
        console.log('Voice WebSocket closed')
        setState(s => ({ ...s, status: 'ended' }))
      }

    } catch (error) {
      console.error('Failed to start call:', error)
      setState(s => ({
        ...s,
        status: 'error',
        error: error instanceof Error ? error.message : 'Failed to access microphone',
      }))
    }
  }

  const handleMessage = (data: any) => {
    switch (data.type) {
      case 'transcript':
        aiResponseBufferRef.current = ''
        setState(s => ({ ...s, transcript: data.text, status: 'thinking', aiResponse: '' }))
        break
      case 'ai_thinking':
        aiResponseBufferRef.current = ''
        setState(s => ({ ...s, status: 'thinking', aiResponse: '' }))
        break
      case 'ai_response':
        aiResponseBufferRef.current = data.text || ''
        setState(s => ({ ...s, aiResponse: aiResponseBufferRef.current }))
        break
      case 'ai_response_chunk': {
        const chunk = data.text || ''
        const buf = aiResponseBufferRef.current
        aiResponseBufferRef.current += (buf && !/[\s.]$/.test(buf) ? ' ' : '') + chunk
        setState(s => ({ ...s, aiResponse: aiResponseBufferRef.current, status: 'speaking' }))
        break
      }
      case 'ai_speaking':
        setState(s => ({ ...s, status: 'speaking' }))
        break
      case 'ai_done':
        setState(s => ({ ...s, status: 'listening' }))
        break
      case 'error':
        setState(s => ({ ...s, status: 'error', error: data.message }))
        break
    }
  }

  const startRecording = (stream: MediaStream, ws: WebSocket) => {
    try {
      // Use PCM (linear16) so backend gets the same style of audio as Twilio – avoids WebM "corrupt/unsupported" from Deepgram/Whisper
      const SAMPLE_RATE = 16000
      ws.send(JSON.stringify({ type: 'audio_format', encoding: 'linear16', sampleRate: SAMPLE_RATE }))

      const ctx = new (window.AudioContext || (window as any).webkitAudioContext)({ sampleRate: SAMPLE_RATE })
      recordContextRef.current = ctx
      const source = ctx.createMediaStreamSource(stream)
      pcmSourceRef.current = source

      const bufferSize = 4096
      const processor = ctx.createScriptProcessor(bufferSize, 1, 1)
      pcmProcessorRef.current = processor

      const pcmBuffer: number[] = []
      // Send in 0.5s chunks so backend can accumulate and we can flush on silence without long delay
      const bytesPerSendChunk = SAMPLE_RATE * 2 * 0.5
      const samplesPerBuffer = bufferSize
      const rmsThreshold = 0.012
      const silenceFramesForFlush = Math.ceil((1.2 * SAMPLE_RATE) / samplesPerBuffer) // ~1.2s silence
      const minSpeechFramesBeforeFlush = Math.ceil((0.5 * SAMPLE_RATE) / samplesPerBuffer) // require at least ~0.5s speech first
      let consecutiveSilentFrames = 0
      let speechFramesCount = 0

      processor.onaudioprocess = (e: AudioProcessingEvent) => {
        const input = e.inputBuffer.getChannelData(0)
        let sumSq = 0
        for (let i = 0; i < input.length; i++) {
          const s = Math.max(-1, Math.min(1, input[i]))
          pcmBuffer.push(s < 0 ? s * 0x8000 : s * 0x7FFF)
          sumSq += input[i] * input[i]
        }
        const rms = Math.sqrt(sumSq / input.length)
        if (rms < rmsThreshold) {
          consecutiveSilentFrames++
          if (
            speechFramesCount >= minSpeechFramesBeforeFlush &&
            consecutiveSilentFrames >= silenceFramesForFlush &&
            ws.readyState === WebSocket.OPEN
          ) {
            ws.send(JSON.stringify({ type: 'flush_speech' }))
            consecutiveSilentFrames = 0
            speechFramesCount = 0
          }
        } else {
          consecutiveSilentFrames = 0
          speechFramesCount++
        }
        while (pcmBuffer.length >= bytesPerSendChunk / 2) {
          const chunk = new Int16Array(bytesPerSendChunk / 2)
          for (let i = 0; i < chunk.length; i++) chunk[i] = pcmBuffer.shift()!
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(chunk.buffer)
          }
        }
      }

      source.connect(processor)
      const silentGain = ctx.createGain()
      silentGain.gain.value = 0
      processor.connect(silentGain)
      silentGain.connect(ctx.destination)
      console.log('Voice: sending PCM linear16 16kHz to server')
    } catch (error) {
      console.error('Failed to start PCM recording:', error)
      // Fallback to WebM if PCM fails (e.g. old browser)
      try {
        const options = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
          ? { mimeType: 'audio/webm;codecs=opus' }
          : MediaRecorder.isTypeSupported('audio/webm') ? { mimeType: 'audio/webm' } : {}
        const mediaRecorder = new MediaRecorder(stream, options)
        mediaRecorderRef.current = mediaRecorder
        mediaRecorder.ondataavailable = (event) => {
          if (event.data.size > 0 && ws.readyState === WebSocket.OPEN) ws.send(event.data)
        }
        mediaRecorder.start(4000)
      } catch (e2) {
        console.error('WebM fallback failed:', e2)
      }
    }
  }

  const playNextInQueue = async () => {
    if (isPlayingAudioRef.current || audioQueueRef.current.length === 0) return
    isPlayingAudioRef.current = true
    const blob = audioQueueRef.current.shift()!
    try {
      const arrayBuffer = await blob.arrayBuffer()
      if (!audioContextRef.current) {
        audioContextRef.current = new AudioContext()
      }
      const ctx = audioContextRef.current
      const audioBuffer = await ctx.decodeAudioData(arrayBuffer)
      const source = ctx.createBufferSource()
      source.buffer = audioBuffer
      source.connect(ctx.destination)
      currentSourceRef.current = source
      source.onended = () => {
        currentSourceRef.current = null
        isPlayingAudioRef.current = false
        playNextInQueue()
      }
      source.start()
    } catch (error) {
      console.error('Error playing audio:', error)
      isPlayingAudioRef.current = false
      playNextInQueue()
    }
  }

  const playAudio = async (blob: Blob) => {
    audioQueueRef.current.push(blob)
    playNextInQueue()
  }

  const endCall = () => {
    cleanup()
    setState(s => ({ ...s, status: 'idle' }))
    onEnd?.()
  }

  const toggleMute = () => {
    if (streamRef.current) {
      const audioTrack = streamRef.current.getAudioTracks()[0]
      if (audioTrack) {
        audioTrack.enabled = !audioTrack.enabled
        setState(s => ({ ...s, isMuted: !audioTrack.enabled }))
      }
    }
  }

  const formatDuration = (seconds: number): string => {
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
  }

  const getStatusDisplay = () => {
    switch (state.status) {
      case 'connecting':
        return (
          <div className="flex items-center justify-center gap-2">
            <Loader2 className="w-5 h-5 animate-spin text-yellow-500" />
            <span>Connecting...</span>
          </div>
        )
      case 'listening':
        return (
          <div className="flex items-center justify-center gap-2">
            <Mic className="w-5 h-5 text-green-500 animate-pulse" />
            <span className="text-green-400">Listening...</span>
          </div>
        )
      case 'thinking':
        return (
          <div className="flex items-center justify-center gap-2">
            <Loader2 className="w-5 h-5 text-amber-400 animate-spin" />
            <span className="text-amber-400">Thinking...</span>
          </div>
        )
      case 'speaking':
        return (
          <div className="flex items-center justify-center gap-2">
            <Volume2 className="w-5 h-5 text-blue-500 animate-pulse" />
            <span className="text-blue-400">AI is speaking...</span>
          </div>
        )
      case 'error':
        return (
          <div className="text-red-400">
            Error: {state.error}
          </div>
        )
      case 'ended':
        return <span>Call ended</span>
      default:
        return <span>Ready</span>
    }
  }

  return (
    <div className="bg-gray-900 rounded-lg p-6 text-white">
      {/* Status */}
      <div className="text-center mb-4">
        {getStatusDisplay()}
      </div>

      {/* Duration */}
      {(state.status === 'listening' || state.status === 'speaking' || state.status === 'thinking' || state.status === 'connected') && (
        <div className="text-center text-2xl font-mono mb-4">
          {formatDuration(duration)}
        </div>
      )}

      {/* Transcript */}
      {state.transcript && (
        <div className="bg-gray-800 rounded-lg p-3 mb-4">
          <div className="text-xs text-gray-400 mb-1">You said:</div>
          <div className="text-sm">{state.transcript}</div>
        </div>
      )}

      {/* AI Response – show while thinking (placeholder) or when we have text (streaming or final) */}
      {(state.status === 'thinking' || state.aiResponse) && (
        <div className="bg-blue-900/50 rounded-lg p-3 mb-4 min-h-[3rem]">
          <div className="text-xs text-blue-400 mb-1">AI:</div>
          <div className="text-sm whitespace-pre-wrap">
            {state.aiResponse || (state.status === 'thinking' ? '…' : '')}
          </div>
        </div>
      )}

      {/* Controls */}
      <div className="flex items-center justify-center gap-4">
        {(state.status === 'listening' || state.status === 'speaking' || state.status === 'thinking' || state.status === 'connected') && (
          <button
            onClick={toggleMute}
            className={`p-4 rounded-full transition-colors ${
              state.isMuted
                ? 'bg-red-500 hover:bg-red-600'
                : 'bg-gray-700 hover:bg-gray-600'
            }`}
            title={state.isMuted ? 'Unmute' : 'Mute'}
          >
            {state.isMuted ? <MicOff size={24} /> : <Mic size={24} />}
          </button>
        )}

        <button
          onClick={endCall}
          className="p-4 rounded-full bg-red-600 hover:bg-red-700 transition-colors"
          title="End call"
        >
          <PhoneOff size={24} />
        </button>
      </div>

      {/* Instructions */}
      <p className="mt-6 text-center text-sm text-gray-400">
        Speak naturally. The AI will respond when you pause.
      </p>
    </div>
  )
}
