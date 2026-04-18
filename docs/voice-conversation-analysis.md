# Voice Conversation Analysis (2026-02-19)

## Delay (time from user message to assistant message)

| # | User question | User @ | Assistant @ | **Delay** |
|---|----------------|--------|-------------|-----------|
| 1 | What are the fundamental skills of Java developers? | 05:30:15.68 | 05:30:38.28 | **22.6 s** |
| 2 | What are the roles and responsibilities of Java developers? | 05:30:45.79 | 05:31:11.84 | **26.0 s** |
| 3 | But makes Java one extra most *(STT: "What makes Java one of the most")* | 05:31:17.42 | 05:31:32.24 | **14.8 s** |
| 4 | preferred language. *(continuation)* | 05:31:32.25 | 05:31:53.36 | **21.1 s** |
| 5 | No. I am asking what makes Java one of the most preferred language. | 05:31:53.37 | 05:31:57.57 | **4.2 s** *(call already ended)* |

- **Target:** ≤ 3 s to first audio.
- **Actual:** ~15–26 s per turn (target missed by a large margin).
- **Main contributors:** RAG (keyword + semantic in parallel), LLM stream, and TTS for full/rest of response.

---

## Accuracy (vs your KB)

| # | Question | Accuracy | Notes |
|---|----------|----------|--------|
| 1 | Fundamental skills of Java developers | **Partial** | Mentioned Java programming, OOP, frameworks, problem-solving. KB also lists: design & architecture, Java build tools (Apache, Gradle, etc.), relational databases, Java testing tools (TestNG, Selenium). Bot omitted several specifics. |
| 2 | Roles and responsibilities | **Good** | Aligned with KB: designing/developing/maintaining Java apps, testing/debugging, SDLC, architecture. |
| 3 | What makes Java one of the most [preferred] | **Poor** | Bot said *"I don't have information"* despite KB having a "What makes Java one of the most preferred languages?" section. RAG likely failed due to STT ("extra" vs "of") and bot violated the “never say I don’t have information” rule. |
| 4 | preferred language. *(continuation)* | **Good** | Correctly cited versatile, platform-independent, JVM, strong community – matches KB. |
| 5 | Re-ask: what makes Java one of the most preferred language | **Wrong** | Bot said *"The knowledge base does not specify"* and suggested asking something else. KB does specify; answer was also sent after the user had hung up. |

---

## Summary

- **Delay:** All responsive turns are **15–26 s**; target of **3 s** is not met.
- **Accuracy:** ~2/5 turns fully correct, 1 partial, 2 wrong (both on “what makes Java preferred” due to retrieval + wording).
- **Fixes to apply:**
  1. Expand RAG query for fragments like “makes Java … most” / “preferred language” so we always search for “what makes Java one of the most preferred languages”.
  2. Strengthen “never say I don’t have information / knowledge base does not specify” and, if possible, add a fallback when RAG returns nothing for “Java” + “preferred”.
  3. Investigate and reduce end-to-end latency (RAG, LLM, TTS) to get close to 3 s.

---

## Timing logs (after adding instrumentation)

On each voice turn the backend logs:

| Log line | Meaning |
|----------|--------|
| `Voice RAG keyword took X.XXs` | Keyword search duration (DB + scoring). |
| `Voice RAG semantic took X.XXs` | Semantic search duration (embedding + similarity). |
| `Voice RAG total (parallel) X.XXs` | Wall time for both RAG searches (max of the two). |
| `Voice pipeline RAG done at X.XXs` | Time from turn start until RAG context is ready. |
| `Voice pipeline LLM first chunk at X.XXs` | Time until first sentence/60 chars ready (TTS for first chunk started). |
| `Voice pipeline LLM stream done at X.XXs` | Time until full LLM response is streamed. |
| `Voice pipeline TTS first chunk (gen+send) took X.XXs` | Time to generate and send first audio segment. |
| `Voice pipeline TTS rest took X.XXs` | Time to generate rest audio (runs in parallel with first playback). |
| `Voice pipeline total X.XXs` | Total time for RAG + LLM + TTS in this handler. |
| `Voice total reply took X.XXs` | End-to-end from user message to assistant reply (includes DB save, etc.). |

Use these to see where time is spent and tune `voice_rag_timeout_seconds` / `voice_max_response_seconds` in config if needed.
