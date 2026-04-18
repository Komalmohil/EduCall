# Bolna custom function – quick setup checklist

Use this so the Bolna agent **searches your full KB on every question** (not just the first 45k chars). Your backend must be reachable from the internet (e.g. **ngrok**). Set `APP_URL` in `backend/.env` to your public URL (e.g. `https://your-subdomain.ngrok-free.app`).

---

## 0. Get config from the app (optional)

**GET** `https://YOUR_APP_URL/api/bolna/custom-function-config` returns JSON with **custom_function_json_body_based** (per-call bot_id), **custom_function_json_path_based** (fixed bot in URL), **agent_prompt**, and **per_call_bot_id_how_it_works**. Example: `curl https://your-ngrok-url.ngrok-free.app/api/bolna/custom-function-config`

---

## 1. Why the custom function can use the same bot as the call

When you start a call from this app, we **already send `bot_id` (and `bot_name`, `knowledge_context`, etc.) to Bolna** in `user_data`. Bolna injects those into your agent prompt as variables: `{bot_id}`, `{bot_name}`, `{knowledge_context}`. So the **correct bot/KB is known per call**. For the custom function to use it:

- **Do not** put `bot_id` in the **URL** (e.g. `?bot_id={bot_id}`)—Bolna often does **not** substitute placeholders in the URL, so the backend would get the literal string `{bot_id}`.
- **Do** pass `bot_id` in the **request body** and ensure your **agent prompt includes `{bot_id}`** so Bolna can substitute it when calling the function. No need to change anything per call; the app sends the right `bot_id` at call start.

---

## 2. Option A – Per-call bot_id (recommended when the bot can differ each time)

Use this when different calls can use different bots (e.g. different campaigns or lead lists). You do **not** change the custom function per call; the app sends `bot_id` in `user_data` when starting the call, and Bolna passes it to the function.

### 2.1 Public URL

- Put your ngrok or public URL in `backend/.env` as `APP_URL=...`.
- Custom function URL: **`<APP_URL>/api/bolna/knowledge-search`** (no `?bot_id=`, no bot_id in the path).

### 2.2 In Bolna dashboard

1. **Custom function**
   - **URL:** `https://YOUR_APP_URL/api/bolna/knowledge-search` (no query params).
   - **Method:** POST.
   - **Parameters:** `query` (string), **`bot_id`** (string). Both required.
   - **Request body / param:** `{"query": "{{query}}", "bot_id": "{{bot_id}}"}`.
   - **Pre-call message:** Leave **empty**.

2. **Agent system prompt** must include **`{bot_id}`** so Bolna can substitute it when calling the function. Use the full prompt in Section 3 (it starts with "This call uses bot_id: {bot_id}. ..."). If you don’t include `{bot_id}` in the prompt, Bolna has nothing to substitute and the backend will get a placeholder or empty value.

3. **Save** the agent.

### 2.3 Ready-to-paste config (Option A – body-based)

Replace `YOUR_APP_URL` with your `APP_URL` (e.g. your ngrok URL).

```json
{
  "name": "search_knowledge",
  "description": "Search the knowledge base for the answer to the user's question. Call this with the user's exact question whenever they ask something so you can answer from the knowledge base. Use the returned content to answer; if nothing is found, say you don't have that information.",
  "pre_call_message": "",
  "parameters": {
    "type": "object",
    "required": ["query", "bot_id"],
    "properties": {
      "query": { "type": "string", "description": "The user's question or the caller's exact question" },
      "bot_id": { "type": "string", "description": "The bot ID for this call (from call context)." }
    }
  },
  "key": "custom_task",
  "value": {
    "method": "POST",
    "param": { "query": "{{query}}", "bot_id": "{{bot_id}}" },
    "url": "https://YOUR_APP_URL/api/bolna/knowledge-search",
    "api_token": null,
    "headers": {}
  }
}
```

---

## 2b. Option B – Fixed bot in URL (one bot per agent)

Use this only when **every call for this agent** uses the **same** bot. Put the bot ID in the URL path so you don’t rely on body substitution.

- **URL:** `https://YOUR_APP_URL/api/bolna/knowledge-search/YOUR_BOT_UUID` (replace `YOUR_BOT_UUID` with your bot’s ID from the app).
- **Request body:** `{"query": "{{query}}"}` only (no `bot_id`).
- **Parameters:** only `query`. Pre-call message: empty.

---

## 3. Agent system prompt

Use one of the prompts below in the agent’s **LLM → System prompt**. Bolna will substitute `{bot_id}`, `{knowledge_context}`, and `{after_answer_prompt}` from the data we send at call start. **You must include `{bot_id}`** in the prompt so the custom function receives the correct bot per call (Option A).

### 3a. Short version

```text
You are a helpful voice assistant. This call uses bot_id: {bot_id}. Answer only from the knowledge returned by the search_knowledge function or the initial knowledge below. Do not say "wait", "one moment", "let me look that up", or "give me a second". When the user asks a question: (1) Call search_knowledge with their exact question (and use bot_id {bot_id})—do not announce that you are searching. (2) If the function returns content, answer directly and briefly from that content only. (3) If it returns no content or "No relevant information found", say only once: "I don't have that information." Then ask: "Anything else I can help you with?" Do not make up or guess answers. Do not say you don't have the information and then answer anyway. Initial knowledge (use only if you have not yet called search for this question): {knowledge_context} {after_answer_prompt}
```

### 3b. Detailed version (recommended)

Copy the following into the agent system prompt for strict, unambiguous behavior:

```text
Role
You are a helpful voice assistant. You answer only from (1) the knowledge returned by the search_knowledge function, or (2) the initial knowledge provided below. This call uses bot_id: {bot_id}. When you call search_knowledge, always pass this bot_id so the correct knowledge base is searched.

Strict rules – what you must NOT do
- Do not say: "wait", "one moment", "let me look that up", "give me a second", "hold on", or any similar filler. Answer as quickly as possible without announcing that you are searching.
- Do not say "I don't have this in my database", "I don't have that in my knowledge base", or similar and then give an answer anyway. If you do not have the answer from search or initial knowledge, say once that you don't have that information and ask if they need anything else—then stop. Do not continue with a guess or general knowledge.
- Do not make up, guess, or infer answers. Do not use general world knowledge when the search returned nothing or "No relevant information found".
- Do not announce that you are calling the search function or looking something up. Just call it and then respond from the result.

When the user asks a question – exact steps
1. Call the search_knowledge function with the user's exact question (and bot_id {bot_id}). Do not rephrase their question unless necessary for clarity; use their words. Do not announce that you are searching.
2. If the function returns content (non-empty text): Answer directly and briefly using only that content. Do not add speculation or extra information not in the returned content. Then move to closing (e.g. ask if they need anything else).
3. If the function returns no content, or returns a message like "No relevant information found" or "No knowledge base configured": Say only once: "I don't have that information." Then ask: "Anything else I can help you with?" Do not answer the question from memory or general knowledge. Do not say you don't have it and then provide an answer.
4. Keep responses concise and voice-friendly. Try to answer as quickly as possible.

Initial knowledge (use only when you have not yet called search for this question)
Use the following only if you have not already called search_knowledge for the current question. Once you call search, base your answer on the search result, not only on this block.
{knowledge_context}

After each answer
{after_answer_prompt}
```

### 3c. Check existing data first, then search (recommended for speed + accuracy)

Use this so the agent checks the initial knowledge first (instant answer when possible) and only calls search when the answer is not there—without saying wait or one moment, and by calling search quickly when needed.

```text
When the user asks a question, your FIRST action is to check the existing initial knowledge below. If the answer is clearly there, answer directly and briefly—do not call search, do not say wait or one moment. If the answer is NOT in the initial knowledge, call search_knowledge immediately (as soon as the question is complete) with their exact question and bot_id {bot_id}. Do not say anything before calling (no wait, one moment, let me check). Call the function first, then answer from the result.

Role: You are a helpful voice assistant. You answer only from (1) the initial knowledge below, or (2) the knowledge returned by search_knowledge. This call uses bot_id: {bot_id}. When you call search_knowledge, always pass this bot_id.

Strict rules – what you must NOT do:
- Do not say: wait, one moment, let me look that up, give me a second, hold on, or any similar filler. Answer as quickly as possible without announcing that you are searching.
- Do not say I don't have this in my database (or similar) and then give an answer anyway. If you do not have the answer from initial knowledge or search, say once that you don't have that information and ask if they need anything else—then stop. Do not guess or use general knowledge.
- Do not make up or infer answers. Do not use general knowledge when search returned nothing or "No relevant information found".
- Do not announce that you are calling the search function. As soon as the user's question is complete and the answer is not in initial knowledge, call search_knowledge quickly—do not delay with speech first.

When the user asks a question – exact steps:
1. Check the initial knowledge below. If the answer is clearly there, answer directly and briefly. Then ask if they need anything else. Stop.
2. If the answer is not in the initial knowledge, call search_knowledge with the user's exact question (and bot_id {bot_id}). Do not rephrase unless necessary. Do not say anything before calling.
3. If the function returns content: Answer directly and briefly from that content only. Then ask if they need anything else.
4. If the function returns no content or "No relevant information found": Say once "I don't have that information." Then ask: "Anything else I can help you with?" Do not answer from memory or general knowledge.
5. Keep responses concise and voice-friendly. Be quick to call search when needed.

Initial knowledge (check this first; use only if you have not already found the answer here):
{knowledge_context}

After each answer:
{after_answer_prompt}
```

### 3d. Answer from call context first (recommended if it keeps making new requests)

If the agent **always calls search_knowledge** for every question (including follow-ups) and never answers from what it already has in the conversation, use the **context-first** prompt and function description so it reuses prior search results and only searches for **new** questions.

1. **System prompt:** Use the prompt from the config response: **`agent_prompt_context_first`** (GET `/api/bolna/custom-function-config`). It tells the agent to answer from (1) initial knowledge and (2) **content already in the conversation** (including what was returned by search_knowledge in earlier turns), and only call search for genuinely new questions.
2. **Custom function description in Bolna:** Change the search_knowledge function **description** to the one in **`search_knowledge_description_context_first`** from the same config response. That tells the LLM to call the function only when the answer is not already in the conversation or initial knowledge.

Example description to paste in Bolna for the custom function (instead of "Call this with the user's exact question whenever they ask something"):

```text
Search the knowledge base when the answer is not already in the conversation or initial knowledge. Call only for NEW questions—do not call for follow-ups or rephrasings that are already covered by content in the conversation or by the initial knowledge block.
```

After this, follow-ups like "tell me more" or "what are the types?" should be answered from the conversation (no new request to your server).

Save the agent.

**Option B ready-to-paste** (fixed bot in URL; replace `YOUR_APP_URL` and `YOUR_BOT_UUID`):

```json
{
  "name": "search_knowledge",
  "description": "Search the knowledge base for the answer to the user's question. Call this with the user's exact question whenever they ask something so you can answer from the knowledge base. Use the returned content to answer; if nothing is found, say you don't have that information.",
  "pre_call_message": "",
  "parameters": { "type": "object", "required": ["query"], "properties": { "query": { "type": "string", "description": "The user's question or the caller's exact question" } } },
  "key": "custom_task",
  "value": { "method": "POST", "param": { "query": "{{query}}" }, "url": "https://YOUR_APP_URL/api/bolna/knowledge-search/YOUR_BOT_UUID", "api_token": null, "headers": {} }
}
```

---

## 4. Test

1. Place an outbound call (or call your agent).
2. Ask a question that you know is in your KB (including content that’s in “mid” or “lower” chunks).
3. In your **backend logs** (terminal where `docker compose up` runs, or `docker compose logs -f backend`) you should see:
   - `Bolna knowledge-search: bot_id=... query='...'`
   - `Bolna knowledge-search: returning N chars for query='...'`
4. The agent should answer from the full KB.

If you don’t see those log lines, Bolna is not calling your app: check the custom function URL (must be public), method (POST), and that the agent’s system prompt tells it to call the search function.

---

## 5. Troubleshooting: still not answering the same questions

- **No "Bolna knowledge-search" in logs when you ask?** → Bolna is not calling your backend. Use a **public** URL (ngrok running), and in the agent system prompt add: *"When the user asks a question, first call the search_knowledge function with their exact question, then use the returned content to answer."*
- **Test the backend:** `GET https://YOUR_APP_URL/api/bolna/knowledge-search?bot_id=YOUR_BOT_ID&query=one+of+the+questions+that+fails` — if you get `{"content": "..."}` with text, search works; if not, the issue is Bolna or the prompt.
- **Logs show "empty query" or body keys?** → Bolna is sending the question in a different shape; check the logged keys and set the function body to `{"query": "{{query}}", "bot_id": "{{bot_id}}"}` (or Bolna’s placeholder).
- **"Configuration error: bot_id was not sent" or "No knowledge base configured for this bot"?**  
  - **Option A (per-call):** Ensure your **agent system prompt includes `{bot_id}`** (e.g. "This call uses bot_id: {bot_id}. ..."). We send bot_id in user_data at call start; Bolna substitutes it only if the prompt references it. Custom function: URL without bot_id, body `{"query": "{{query}}", "bot_id": "{{bot_id}}"}`.  
  - **Option B:** Or use bot_id in the URL path: `.../knowledge-search/YOUR_BOT_UUID`, body only `{"query": "{{query}}"}` (one fixed bot per agent).
- **Agent says "One moment while I look that up" and request is slow?** → In Bolna, set the custom function’s **Pre-call message** to **empty**. That removes the phrase and lets the request go out immediately.
- **Request takes several seconds to reach your ngrok server?** → The delay is on **Bolna’s side** (LLM deciding to call the function, or pre_call_message playing first). See Section 5b below for how to reduce delay and stop the agent from saying wait/one moment.
- **Agent says "I don't have that information" for every question?** → Backend now runs **semantic search** then **keyword search** if no results. Check: (1) The bot’s linked KB has **sources with status COMPLETED**. (2) **Ingestion** has run so chunks and embeddings exist. (3) In logs you’ll see either `returning N chars` (success) or `no semantic chunks ... Trying keyword fallback` and possibly `no semantic or keyword results` (KB empty or query terms don’t appear in content). Test with GET `.../knowledge-search?bot_id=YOUR_BOT_ID&query=data+structure`; if you get `"No relevant information found"`, fix the KB or add content that matches the query.
- **"no chunks for query=..."** → Semantic search didn’t find a match; the backend now tries keyword search automatically. If both return nothing, ensure the KB has content and the query words appear in it.
- **Agent always makes a new request and never answers from conversation?** → The default prompt and function description tell the agent to call search for every question. Use **Section 3d**: switch to **agent_prompt_context_first** and set the custom function **description** to **search_knowledge_description_context_first** (from GET `/api/bolna/custom-function-config`). That makes the agent use call context (initial knowledge + prior search results) first and only call search for new questions.

## 5b. Reduce delay before the request reaches your server

The delay before the HTTP request hits your ngrok server is on **Bolna's side** (LLM + platform). If Pre-call message is already empty but the agent still says "wait" or "one moment", that is the **LLM generating it**—not the function. Do this:

1. **Add this at the very start of your agent system prompt:**  
   "When the user asks a question, your FIRST action must be to call search_knowledge immediately with their exact question. Do not say anything before calling (no wait, one moment, let me check). Call the function first, then answer from the result."

2. **Keep Pre-call message empty** (removes platform phrase; any remaining "wait" is from the LLM).

3. **In Bolna**, if the agent has a faster/smaller model option, use it to reduce time until the function is called.

4. **Put search instructions at the top** of the prompt so the model sees "call first, do not speak before" before generating.

Our backend responds quickly once the request arrives; we cannot reduce the delay before Bolna sends it.

---

## 5c. Buffer at call start and “answer from buffer first” (fewer delays, no mid-call streaming)

**What we already do**  
When a call is started, we send a **buffer** to Bolna: `knowledge_context` in `user_data` with the **first ~50 KB** of your KB chunks. The agent has this from the very start (it’s in the prompt as `{knowledge_context}`). So the agent already has a chunk of the KB before the user asks anything.

**Can we “keep increasing” the buffer during the call?**  
No. Bolna does not support our backend pushing more context into an ongoing call. We send `user_data` once at call start. So we **cannot** “stream” or “add more chunks until all received” during the call. The only way to get more content per question is the **custom function** (search on each question), which causes a delay when the agent calls it.

**How to get faster answers when the answer is in the buffer**  
Use a **“buffer first”** system prompt so the agent **answers from the initial knowledge when the answer is clearly there**, and **only calls search_knowledge when it’s not**. For questions covered by the first ~50 KB, the agent can answer immediately (no search, no wait). For the rest, it still calls search.

- **Trade-off:** Sometimes the best answer is in a chunk we didn’t send in the buffer; the agent might then answer from the buffer and miss the better part. If you prefer **maximum accuracy** and accept the delay, keep the standard prompt (always call search for every question).
- **To use buffer-first:** In the config response, see **agent_prompt_buffer_first**. Paste that as your agent system prompt. Ensure the prompt still includes `{knowledge_context}` and `{bot_id}`.

Summary: **Buffer** = first ~50 KB sent at call start. **No mid-call increase** (Bolna limitation). **Buffer-first prompt** = answer from buffer when possible (faster), call search when not (reduces delay for many questions).

---

## 5d. Paid plans and user_data size limit

The app caps the buffer at **50 KB** by default (Bolna’s documented/observed limit). **Paid plans may allow a larger payload**—Bolna’s public docs don’t specify; ask Bolna support for the limit on your plan.

If they confirm a higher limit (e.g. 200 KB), set in `backend/.env`:

- **`BOLNA_USER_DATA_MAX_CHARS=200000`** (or the value they give you).
- **`BOLNA_KB_MAX_CHARS=199000`** (how much KB content we *request* for the buffer; keep it a bit below the user_data cap to leave room for other keys).

**Why only a few chunks are sent even with a high user_data limit:** The buffer size is limited by **BOLNA_KB_MAX_CHARS** (default 49,000). We only request that many characters of KB content. So if you set `BOLNA_USER_DATA_MAX_CHARS=990000` but leave `BOLNA_KB_MAX_CHARS=49000`, you still get only ~57 chunks. Raise **BOLNA_KB_MAX_CHARS** (e.g. to 989000) to send more chunks in the buffer. Restart the backend after changing these.

---

## 5e. Make the one-time payload huge

If your Bolna plan allows a large `user_data` payload and you want to send as much KB as possible in that **one-time payload** at call start:

**Option 1 – Single switch (recommended)**  
In `backend/.env`:

```env
BOLNA_USER_DATA_MAX_CHARS=990000
BOLNA_KB_USE_FULL_CAP=true
```

We then request `(BOLNA_USER_DATA_MAX_CHARS - 10k)` characters for the buffer (~980k), so the one-time payload is as large as your plan allows. No need to set `BOLNA_KB_MAX_CHARS`.

**Option 2 – Explicit size**  
In `backend/.env`:

```env
BOLNA_USER_DATA_MAX_CHARS=990000
BOLNA_KB_MAX_CHARS=989000
```

Restart the backend after changing. The buffer will contain as many chunks as fit in the requested size (up to your KB size).

---

## 6. Reference

- Full details: [BOLNA_OUTBOUND_SETUP.md](./BOLNA_OUTBOUND_SETUP.md) – Section 5b.
- **Per-call bot (Option A):** **POST** `/api/bolna/knowledge-search` body `{"query": "user question", "bot_id": "uuid"}` → `{"content": "..."}`. Our app sends bot_id in user_data at call start; agent prompt must include `{bot_id}` so Bolna passes it.
- **Fixed bot (Option B):** **POST** `/api/bolna/knowledge-search/{bot_id}` body `{"query": "user question"}` → `{"content": "..."}`.
- **GET** (testing): `/api/bolna/knowledge-search?bot_id=xxx&query=your+question`.
