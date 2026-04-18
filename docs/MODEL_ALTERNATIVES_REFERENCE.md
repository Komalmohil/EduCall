# Model & Component Alternatives for AI Voice Assistant

This document maps **what your project currently uses** to **alternatives from your available list**, and whether switching is beneficial.

---

## Current Project Stack (Summary)

| Component | What You Use Today | Notes |
|-----------|---------------------|--------|
| **LLM (chat/generation)** | OpenAI `gpt-4o-mini` (chat), `gpt-4-turbo-preview` (main) | Single provider: `OpenAIProvider` in `app/llm/` |
| **Embeddings (RAG)** | OpenAI `text-embedding-3-small` (1536 dim) | Via same LLM provider’s `embed()` in `app/rag/embedder.py` |
| **Vector store** | Custom: embeddings in DB (`KnowledgeChunk.embedding`), cosine similarity in Python | Not ChromaDB/Qdrant |
| **Orchestration** | Custom (orchestrator, tools, RAG retriever) | Not full LangChain/LangGraph |
| **Voice** | Deepgram (STT), ElevenLabs/Sarvam (TTS), Twilio | Unchanged by this doc |

---

## Single reference table (Tables 1–3 combined)

| **Replaces in project** | **Alternative** | **Provider** | **What it can be used for** |
|------------------------|-----------------|--------------|-----------------------------|
| Chat LLM (OpenAI gpt-4o-mini / main) | Qwen3 235B A22B | OpenRouter | RAG + reasoning; 128K context; free tier |
| Chat LLM | Qwen3 30B A3B | OpenRouter | RAG + fast inference; 128K; free tier |
| Chat LLM | Llama 4 Scout 17B:16E | OpenRouter | Long-doc RAG; 512K context; free tier |
| Chat LLM | Llama 4 Maverick 17B:128E | OpenRouter | Complex RAG; 256K context; free tier |
| Chat LLM | DeepSeek R1 0528 | OpenRouter | Reasoning + RAG; 128K; free tier |
| Chat LLM | DeepSeek V3 0324 | OpenRouter | General RAG; 128K; free tier |
| Chat LLM | Gemma 3 27B | OpenRouter | Balanced RAG; 128K; free tier |
| Chat LLM | Mistral Small 3.1 24B | OpenRouter | Structured RAG; 128K; free tier |
| Chat LLM / expansion | Phi-4 Reasoning Plus | OpenRouter | Analytical RAG, expansion; 32K; free tier |
| Chat LLM (dev/light) | Llama 3.1 8B | OpenRouter or Ollama | Lightweight RAG; 128K; free on both |
| Chat LLM (dev/light) | Qwen 2.5 7B | OpenRouter or Ollama | Multilingual RAG; 128K; free on both |
| Chat LLM (dev/light) | Mistral 7B v0.3 | OpenRouter or Ollama | Fast RAG; 32K; free on both |
| RAG embeddings (OpenAI) | nomic-embed-text | Ollama | General RAG embedding; 768 dim, 8K context; free |
| RAG embeddings | mxbai-embed-large | Ollama | High-quality embed; 1024 dim, 512 context; free |
| RAG embeddings | all-minilm (L6-v2) | Ollama | Fast, lightweight embed; 384 dim, 256 context; free |
| RAG embeddings | snowflake-arctic-embed | Ollama | Enterprise RAG; 1024 dim, 512 context; free |
| RAG embeddings | bge-large-en-v1.5 | Ollama | English RAG; 1024 dim, 512 context; free |
| Vector store (DB + cosine) | ChromaDB | — | Dedicated vector index; faster at scale; optional |
| Vector store | Qdrant | — | Scale, filtering, hybrid search; optional |
| Orchestration (custom) | LangChain | — | Document loaders, prompts, chains; optional |
| Orchestration | LangGraph | — | Agent graphs, multi-step reasoning; optional |
| UI (current frontend) | Streamlit / Chainlit | — | Separate prototype/chat UI only; not recommended to replace |

---

## Best choices: recommended replacements

Curated picks for what to replace, with rationale, benefit, and use.

| **Replaces** | **Best choice** | **Why this choice** | **Benefit** | **What it will be used for** |
|--------------|-----------------|----------------------|-------------|------------------------------|
| **Chat LLM** (OpenAI) | **Qwen3 30B A3B** via OpenRouter | Best balance of free tier, 128K context, fast inference, and very good quality; drop-in (same API as OpenAI). | No OpenAI chat cost; same or better RAG quality; low integration effort. | Voice/chat replies, tool use, RAG context consumption, and optional query expansion. |
| **Chat LLM** (local/dev) | **Llama 3.1 8B** via Ollama | Free on both OpenRouter and Ollama; lightweight and good for dev; unlimited requests on office GPU. | Zero cost and no rate limits when using Ollama; fast iteration. | Local development, demos, and lightweight RAG when you don’t need the largest models. |
| **Chat LLM** (max quality / long docs) | **Llama 4 Scout 17B:16E** via OpenRouter | 512K context and excellent long-doc RAG; free on OpenRouter. | Handle very long knowledge bases and multi-doc context in one call. | Long-document RAG, complex multi-turn voice/chat with large context. |
| **RAG embeddings** (OpenAI) | **nomic-embed-text** via Ollama | Most widely recommended free embedder; 8K context, 768 dim, good quality; runs on your GPU. | No embedding API cost; data stays on-prem; predictable latency. | Semantic search over knowledge chunks, query embedding for RAG retrieval (requires re-index and dim=768). |
| **RAG embeddings** (higher quality) | **mxbai-embed-large** via Ollama | Higher-quality embeddings, 1024 dim, 512 context; still free on Ollama. | Better retrieval quality than nomic for English-heavy content. | Same as above when you prefer quality over smallest dimension; requires re-index and dim=1024. |
| **Vector store** (DB + cosine) | **ChromaDB** | Easiest dedicated vector store to add; open-source, good Python support, no extra infra if running locally. | Faster similarity search at scale; cleaner separation of vector index from app DB. | Storing and querying RAG chunk embeddings when chunk count or latency grows (optional upgrade). |
| **Orchestration** (custom) | **Keep current** or **LangChain** | Your flow is valid; LangChain is the best optional choice if you want standard loaders and chains. | Keeping current = no churn; LangChain = reusable loaders, prompts, and integrations. | Current: voice agent + tools + RAG. LangChain: same plus document loaders and prompt templates if you adopt it. |
| **UI** (current frontend) | **Keep current** | Your VoiceCall widget and embed are purpose-built for the product; Streamlit/Chainlit are for prototypes. | No rewrite; best UX for voice and embed. | Voice assistant UI, embed widget, admin; do not replace with Streamlit/Chainlit. |

---

## 1. LLM (Generation) — Replacements for OpenAI Chat

Your app uses **OpenAI** for: voice/chat replies, tool use, RAG context consumption, and optional query expansion. The client is in `app/llm/openai_provider.py` (no `base_url` today). **OpenRouter is OpenAI-compatible** (same API); you’d set `base_url="https://openrouter.ai/api/v1"` and use an OpenRouter API key.

| Alternative Model | Replaces | Benefit | Effort |
|-------------------|----------|---------|--------|
| **Qwen3 235B A22B** (OpenRouter) | `gpt-4o-mini` / main chat | Free tier, 128K context, strong RAG + reasoning | Low: config + base_url + model id |
| **Qwen3 30B A3B** (OpenRouter) | `gpt-4o-mini` | Free, 128K, fast inference, very good quality | Low |
| **Llama 4 Scout 17B:16E** (OpenRouter) | Main/chat | 512K context, excellent long-doc RAG | Low |
| **Llama 4 Maverick 17B:128E** (OpenRouter) | Main/chat | 256K, complex RAG | Low |
| **DeepSeek R1 0528** (OpenRouter) | Main/chat | Strong reasoning + RAG, 128K | Low |
| **DeepSeek V3 0324** (OpenRouter) | Main/chat | General RAG, 128K | Low |
| **Gemma 3 27B** (OpenRouter) | Chat | Balanced RAG, 128K | Low |
| **Mistral Small 3.1 24B** (OpenRouter) | Chat | Structured RAG, 128K | Low |
| **Phi-4 Reasoning Plus** (OpenRouter) | Expansion / lightweight tasks | Analytical RAG, 32K, good for expansion | Low |
| **Llama 3.1 8B** (OpenRouter or Ollama) | Chat / dev | Lightweight, good for dev; free on both | Low (OpenRouter) / Medium (add Ollama provider) |
| **Qwen 2.5 7B** (OpenRouter or Ollama) | Chat / dev | Multilingual RAG, good | Same as above |
| **Mistral 7B v0.3** (OpenRouter or Ollama) | Chat / dev | Fast RAG | Same as above |

**Verdict:**  
- **OpenRouter:** Drop-in alternative for **chat/completion** (and optionally embeddings, see below). Use one of the free OpenRouter models (e.g. Qwen3 30B, DeepSeek V3, Llama 4 Scout) to reduce cost or get larger context.  
- **Ollama (office GPU):** Requires a second provider (e.g. `OllamaProvider`) and config; best for **local/dev** and unlimited requests. Your current flow is fine; switching to OpenRouter or adding Ollama is optional and improves cost/flexibility.

---

## 2. Embeddings (RAG) — Replacements for OpenAI Embeddings

Your app uses **OpenAI `text-embedding-3-small`** (1536 dimensions). Embeddings are produced in `app/rag/embedder.py` and stored in `KnowledgeChunk.embedding`. **Dimension is fixed per model**; changing embedding model requires **re-embedding all existing chunks** and updating `embedder.embedding_dim`.

| Alternative Embedding Model | Replaces | Dimension | Benefit | Effort |
|-----------------------------|----------|-----------|---------|--------|
| **nomic-embed-text** (Ollama) | `text-embedding-3-small` | 768 | Free, 8K context, good quality; no API cost | High: new embedder (or Ollama client), re-index all chunks, set dim=768 |
| **mxbai-embed-large** (Ollama) | `text-embedding-3-small` | 1024 | Free, 512 context, high quality | High: same as above, dim=1024 |
| **all-minilm (L6-v2)** (Ollama) | `text-embedding-3-small` | 384 | Fast, lightweight | High: dim=384, re-index |
| **snowflake-arctic-embed** (Ollama) | `text-embedding-3-small` | 1024 | Enterprise RAG, 512 context | High: dim=1024, re-index |
| **bge-large-en-v1.5** (Ollama) | `text-embedding-3-small` | 1024 | Strong English RAG, 512 context | High: dim=1024, re-index |

**Verdict:**  
- **Staying on OpenAI embeddings** is fine and keeps implementation simple.  
- **Switching to Ollama embeddings** (e.g. nomic-embed-text) is useful for **zero embedding cost** and **data staying on-prem**; effort is high (new code path + full re-index).  
- Your **current flow is OK**; consider Ollama embeddings only if you need cost savings or local-only data.

---

## 3. Vector Database — ChromaDB / Qdrant vs Current Custom Store

Your project uses a **custom vector store**: embeddings in `KnowledgeChunk` (DB column), similarity computed in Python (cosine). Your list recommends **ChromaDB or Qdrant**.

| Alternative | Replaces | Benefit | Effort |
|-------------|----------|---------|--------|
| **ChromaDB** | Current in-DB + Python cosine search | Dedicated vector index, potentially faster at scale, easy local setup | Medium: new client, migration of chunks, change `app/rag/retriever.py` |
| **Qdrant** | Same | Scale, filtering, hybrid search support | Medium–High: same as above |

**Verdict:**  
- **Current approach is OK** for moderate chunk counts and single-DB deployment.  
- **ChromaDB/Qdrant** become useful if you grow to very large knowledge bases or need better vector search performance; they are **optional** upgrades, not required for your current flow.

---

## 4. Orchestration — LangChain / LangGraph vs Current Custom Flow

Your app uses **custom orchestration** (orchestrator, tools, RAG retriever). Your list recommends **LangChain / LangGraph**.

| Alternative | Replaces | Benefit | Effort |
|-------------|----------|---------|--------|
| **LangChain** | Parts of RAG (loaders, prompts, chains) | Pre-built document loaders, prompt templates, integrations | Medium: refactor RAG and possibly chat flow |
| **LangGraph** | Custom orchestrator/tool loop | Structured agent graphs, checkpoints, multi-step reasoning | High: redesign orchestration |

**Verdict:**  
- **Your current flow is fine.** LangChain/LangGraph are **optional** for richer agent patterns or standardization; not required for “is my flow OK?” — your flow is valid.

---

## 5. UI — Streamlit / Chainlit vs Your Frontend

Your list recommends **Streamlit or Chainlit** for UI. Your project has its **own frontend** (e.g. VoiceCall widget, admin, embed).

| Alternative | Replaces | Benefit | Effort |
|-------------|----------|---------|--------|
| **Streamlit / Chainlit** | Current frontend | Rapid prototyping, chat-focused UI | High: replace or duplicate frontend |

**Verdict:**  
- **Keep your current UI** for the voice assistant and embed experience. Streamlit/Chainlit are **not necessary** for this project.

---

## 6. Quick Reference: “What Can Replace What”

| Use in project | Can replace with (from your list) | Main benefit |
|----------------|-----------------------------------|--------------|
| **Chat LLM** (OpenAI) | Qwen3 235B/30B, Llama 4 Scout/Maverick, DeepSeek R1/V3, Gemma 3 27B, Mistral Small 3.1, Phi-4, Llama 3.1 8B, Qwen 2.5 7B, Mistral 7B (via OpenRouter or Ollama) | Cost (free tier), context size, or local/dev |
| **RAG embeddings** (OpenAI) | nomic-embed-text, mxbai-embed-large, all-minilm, snowflake-arctic-embed, bge-large-en-v1.5 (Ollama) | Free, on-prem; requires re-index and new dim |
| **Vector store** (DB + Python cosine) | ChromaDB or Qdrant | Scale and dedicated vector search (optional) |
| **Orchestration** (custom) | LangChain / LangGraph | Standardization, advanced agents (optional) |
| **UI** (current frontend) | Streamlit / Chainlit | Only if you want a separate prototype UI (not recommended to replace current) |

---

## 7. Recommended Next Steps (If You Want to Switch)

1. **Try OpenRouter for chat (easiest)**  
   - In `app/llm/openai_provider.py`, support `openai_base_url` and `openai_api_key` from config.  
   - Set `OPENAI_BASE_URL=https://openrouter.ai/api/v1` and `OPENAI_API_KEY=<openrouter_key>`, and set `CHAT_OPENAI_MODEL` to an OpenRouter model id (e.g. `qwen/qwen3-30b-a3b` or `deepseek/deepseek-v3`).  
   - No change to embeddings or vector store.

2. **Optional: Add Ollama as second LLM provider**  
   - Implement `OllamaProvider` (OpenAI-compatible API) and choose it via env (e.g. `LLM_PROVIDER=ollama`) for local/dev with Llama 3.1 8B, Qwen 2.5 7B, or Mistral 7B.

3. **Optional: Ollama embeddings**  
   - Add an embed path that calls Ollama (e.g. nomic-embed-text), set dimension to 768 (or 1024 for mxbai/bge/arctic), and run a **one-time re-ingestion** of all knowledge chunks.  
   - Only do this if you need free/on-prem embeddings.

4. **Optional: ChromaDB/Qdrant**  
   - Consider only when your chunk count or latency demands it; your current DB + cosine is acceptable for many use cases.

---

## Summary

- **Your current flow is OK.** The models and tools you listed **can** be used as alternatives; they are **optional** improvements.
- **Most impactful, low-effort change:** Use **OpenRouter** for the **chat LLM** (same code, config + base_url + model id) for free tier and/or larger context.
- **Embeddings:** Stay on OpenAI unless you need **free/on-prem**; then Ollama embeddings + re-index.
- **Vector DB and orchestration:** Optional upgrades; your custom store and orchestrator are valid.
- **UI:** Keep your current frontend; Streamlit/Chainlit are not required for this project.
