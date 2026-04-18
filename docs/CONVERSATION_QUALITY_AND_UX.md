# Conversation Quality & User Experience

This document covers **factors that affect quality** and **improvements** for both **voice (calls)** and **chat** in the AI voice assistant.

---

## 1. Factors That Affect Quality

### Voice (browser / Twilio / LiveKit)

| Factor | Impact | Where it’s controlled |
|--------|--------|-------------------------|
| **STT accuracy** | Wrong words → wrong answers, repeated “I didn’t catch that” | Deepgram/Whisper model, `browser_voice.py` (WebM vs PCM), mic quality |
| **Audio buffer / end-of-speech** | Too short → cut-off questions; too long → slow reply | `PCM_BUFFER_SECONDS` (8s), `flush_speech`, Deepgram `utterance_end_ms` (Twilio) |
| **Echo / bot voice in mic** | Bot’s TTS transcribed as “user” → wrong replies | `_last_speak_end_time` (3.5s mute after bot speaks) in `browser_voice.py` |
| **RAG latency** | Slow RAG → long “thinking” or timeout → fallback “I don’t have that” | `get_rag_context_for_voice` timeouts (keyword 0.5s, semantic 1.0s), DB/embedding speed |
| **LLM latency** | Slow model → user waits, may repeat | `get_ai_response` 15s timeout, model choice (`gpt-4-turbo-preview`), `max_tokens=150` |
| **TTS latency** | Delay before user hears reply | OpenAI TTS (`tts-1`), network, chunk size |
| **Message history size** | Too large → slower LLM, drift; too small → loses context | Last 3 exchanges (6 msgs) in `browser_voice.py` |
| **Fallback / greeting** | Wrong tone or too generic → poor experience | Bot prompts (Greeting, Fallback) in dashboard |
| **Network / WebSocket** | Drops, latency → choppy audio, disconnects | Client/server stability, timeouts (e.g. 30s receive) |

### Chat

| Factor | Impact | Where it’s controlled |
|--------|--------|-------------------------|
| **Response timeout** | Very slow or stuck → user sees error instead of answer | `chat_response_timeout_seconds` (90s), `_process_message_with_timeout` |
| **RAG quality** | Wrong or missing context → wrong or generic answers | `get_context_for_query`, `retrieval_top_k`, chunk size/overlap, KB content |
| **LLM context** | Too much history → slow, expensive; too little → loses thread | `messages[-10:]` in orchestrator, tool message sanitization |
| **Typing indicator** | No feedback → user thinks it’s stuck | `typing: true/false` in WebSocket, `ChatWidget` |
| **Session staleness** | Old context → confusing replies | `chat_stale_hours` (2h), state reset on reconnect |
| **Error handling** | Generic or missing errors → user confused | `error` type in WebSocket, timeout message |
| **Human handoff** | No clear “agent joined” → confusion | `control_mode`, `agent_joined` / agent_typing in widget |

### Shared (voice + chat)

| Factor | Impact |
|--------|--------|
| **Bot system prompt & fallback** | Consistency, tone, and when to say “I don’t have that” |
| **Knowledge base content** | Correct, up-to-date, well-chunked content → better RAG answers |
| **Rate limits / API keys** | 429 or missing keys → failures and fallbacks |
| **Database load** | Slow queries → RAG and state updates slow |

---

## 2. Improvements for Better UX

### Already in place

- **Voice:** “ai_thinking” so user knows the bot is working.
- **Voice:** 3.5s mute after bot speaks to avoid transcribing echo.
- **Voice:** Consecutive empty transcripts (4+) before saying “I didn’t catch that” to avoid interrupting.
- **Chat:** Typing indicator and timeout with a clear message.
- **Chat:** History on reconnect; session reset when stale.
- **Shared:** Bot-specific greeting and fallback; RAG scoped to bot’s KBs.

### Recommended improvements

#### A. Voice

1. **Tune buffer / end-of-speech**
   - Increase `PCM_BUFFER_SECONDS` (e.g. 10–12s) if users often ask long questions and get cut off.
   - Keep 3.5s post-speech mute; reduce only if users consistently wait longer before speaking.

2. **Faster RAG for voice**
   - Keep `keyword_timeout` and `semantic_timeout` tight (e.g. 0.5s / 1.0s).
   - Optionally try `get_rag_context_for_voice` with slightly lower `top_k` (e.g. 3) for first reply to reduce latency.

3. **Clear timeout message**
   - When `get_ai_response` times out (15s), you already send: *“I’m taking a bit longer than usual. Please try again in a moment.”* Keep it; ensure TTS speaks it.

4. **Streaming TTS (future)**
   - Send audio chunks as they’re ready instead of one big blob to reduce time-to-first-byte.

#### B. Chat

1. **Progressive feedback**
   - Already: `typing: true`. Optional: separate “searching knowledge…” vs “thinking…” if you add a `phase` in the WebSocket payload.

2. **Timeout message**
   - Already: *“The request is taking longer than usual. Please try again in a moment.”* Consider adding a “Retry” action in the UI.

3. **Session and history**
   - Keep `chat_stale_hours`; consider making it configurable per bot.
   - History window (`messages[-10:]`) is a good balance; avoid growing without limit.

#### C. Shared

1. **Bot prompts**
   - Keep system prompt and fallback in the bot’s prompt panel; train users to set a clear, concise fallback (e.g. “I don’t have that in my notes. Would you like me to connect you with the team?”).

2. **RAG**
   - Ensure KBs are chunked well (`chunk_size` / `chunk_overlap` in config).
   - For voice, `get_rag_context_for_voice` already uses keyword + semantic in parallel; keep that.

3. **Observability**
   - Use Langfuse (or similar) to track latency (RAG, LLM, TTS) and failure rates so you can spot regressions.

4. **Graceful degradation**
   - If RAG times out, answer with fallback instead of generic “technical issue”; you already do this in voice. Ensure chat does the same when RAG fails.

---

## 3. Quick reference: key files

| Area | File |
|------|------|
| Browser voice (buffer, STT, LLM, TTS, echo) | `backend/app/voice/browser_voice.py` |
| Twilio voice | `backend/app/voice/twilio_stream.py` |
| Chat WebSocket, timeout, greeting | `backend/app/api/websocket.py` |
| Conversation logic, RAG, tools | `backend/app/core/orchestrator.py` |
| Voice RAG (keyword + semantic) | `backend/app/rag/retriever.py` → `get_rag_context_for_voice` |
| Timeouts, model, RAG config | `backend/app/config.py` (e.g. `voice_ai_response_timeout_seconds`, `chat_response_timeout_seconds`, `chat_stale_hours`) |
| Chat UI, typing | `frontend/src/components/widget/ChatWidget.tsx` |
| Voice UI, thinking/speaking | `frontend/src/components/widget/VoiceCall.tsx` |

---

## 4. UX suggestions assessment (streaming, fillers, silence)

These are common recommendations (e.g. from ChatGPT) and how they **fit this codebase**.

| Suggestion | Fit | Effort | Notes |
|------------|-----|--------|--------|
| **Use streaming ASR** | Medium | High | Today: batch Deepgram/Whisper per chunk. Streaming = Deepgram Live (WebSocket) or stream audio + partial transcripts. Reduces perceived latency and cut-offs; requires new API integration and state. **Worth it if** you need real-time captions or faster “I heard you” feedback. |
| **Use streaming LLM responses** | **High** | Medium | Currently `chat.completions.create` (no stream). Use `stream=True`, consume chunks, and either (a) send `ai_response` incrementally to client, or (b) buffer until sentence end then TTS that sentence. **Best single change** for “answer starts sooner”. |
| **Start TTS before full answer is ready** | **High** | Medium (after streaming LLM) | Depends on streaming LLM: buffer stream to sentence boundaries, call TTS per sentence, play while next sentence generates. OpenAI TTS is full-text per request, so you’d do “sentence 1 → TTS → play; sentence 2 → TTS → play” in parallel with streaming. **Strong UX win** once streaming LLM is in place. |
| **Reduce system prompt size** | **High** | Low | You already keep history to 6 messages and concise instructions. Further: cap bot system prompt length (e.g. first 500 chars), or summarize RAG into fewer tokens. **Easy win** for lower latency and cost. |
| **Limit response length** | **High** | Low | You already use `max_tokens=150`. Can add “One or two short sentences” to system prompt and optionally reduce to 100–120 for voice. **Easy win.** |
| **Add slight natural fillers** | **High** | Low | Right after `ai_thinking`, optionally speak a short phrase (“Let me check…”, “Hmm, one moment.”) then generate the real answer. Makes the wait feel intentional. **Easy win**; can be configurable or bot-specific. |
| **Tune silence detection** | **High** | Low | **Important.** You have: (1) Frontend: `rmsThreshold`, ~1.2s silence before `flush_speech`, ~0.5s min speech (VoiceCall.tsx). (2) Backend: `PCM_BUFFER_SECONDS` (8s). Tuning: make `PCM_BUFFER_SECONDS` configurable; on frontend consider slightly lower silence threshold so long pauses don’t feel stuck, or higher so quick pauses don’t cut the user off. **Easy win** to make configurable and document. |

**Suggested order:** (1) Silence tuning + fillers + prompt/length → (2) Streaming LLM → (3) TTS per sentence (with streaming) → (4) Streaming ASR if you need real-time captions or faster “heard you”.

---

## 5. Summary

**Quality is affected by:** STT accuracy, audio buffering and echo handling, RAG and LLM latency, timeouts, message history size, bot prompts and fallback, network stability, and KB content.

**To improve UX:** keep and refine thinking/typing indicators, tune buffer and timeouts for voice, keep RAG fast and scoped to the bot, use clear timeout and fallback messages, and monitor latency and errors. The suggestions above can be applied step by step without big architectural changes.

**Quick wins from the “streaming/fillers/silence” list:** reduce system prompt size, limit response length (you already do), add optional fillers (“Let me check…”), and make silence/buffer tuning configurable (see §4).

**Implemented:** (1) `voice_filler_phrase` in config — set to e.g. `Let me check…` to speak a short phrase right after the user speaks. (2) `voice_pcm_buffer_seconds` — tune how long PCM is buffered before STT (default 8). (3) Bot system prompt is capped at 800 chars and voice instruction says “Prefer 1-2 [sentences] for voice”.
