# Bolna AI – Outbound call setup and testing

Use Bolna for outbound lead calls so you get **the same behaviour** (lead submitted → gets call from default bot, answers from KB) with **lower delay**: **Bolna handles STT, LLM, and TTS** – our backend does **not** run Deepgram, RAG, OpenAI, or TTS for that call. Twilio is still used only as caller ID when Bolna places the call.

---

## 1. Prerequisites

- **Twilio account** with a phone number (used as caller ID when Bolna calls).
- **Lead** in the app with a valid phone number (E.164, e.g. `+919876543210`).
- **Backend** can reach `https://api.bolna.ai`.

---

## 2. Bolna account and API key

1. Sign up at **https://platform.bolna.ai**.
2. Go to **Developers** (left menu) → **Generate a new API Key**.
3. Copy and save the key (it’s shown only once). You’ll set it as `BOLNA_API_KEY` in `.env`.

---

## 3. Create a Bolna agent

1. In Bolna dashboard, go to **Agents** → **Create agent** (or **+ New agent**).
2. Set:
   - **Name** (e.g. "Outbound lead caller").
   - **Welcome message**: use the variable **`{bot_name}`** so the app’s default bot is announced (e.g. `Hello, this is {bot_name}. How can I help you today?`). The app sends the bot’s name (e.g. "Tom" or "Signity Bot") in `user_data` so the caller hears "Hello, this is Tom" instead of a generic greeting.
3. **LLM / model**: Choose a model (e.g. OpenAI) and configure the **system prompt**. See **Section 3a** below – the system prompt **must** include the exact variable `{knowledge_context}` or the agent will not answer from your KB.
4. **Knowledge base (optional):**
   - In the agent’s **Knowledge base** / **LLM** tab, add a KB (upload PDFs or add URLs).
   - This is the “KB assigned to that bot” – create one agent per bot if you have different KBs.
5. **Voice**: Pick input/output voice (Bolna handles TTS/STT).
6. **Save** the agent.
7. Copy the **Agent ID** (UUID, e.g. `123e4567-e89b-12d3-a456-426655440000`). You’ll use it as `DEFAULT_BOLNA_AGENT_ID`.

---

## 3a. Critical: Agent must use `{knowledge_context}` to answer from your KB

If the agent **does not answer questions** from your knowledge base, the cause is almost always that the **system prompt** in Bolna does not include the variable `{knowledge_context}`. Bolna replaces that placeholder with the KB text our app sends on each call.

**Do this in the Bolna dashboard:**

1. Open your **Agent** → go to the **LLM** (or **Model** / **System prompt**) section.
2. In the **system prompt** (the instructions the LLM sees), add the following. You can copy-paste and then add your own instructions above or below:

```text
You are a helpful voice assistant. Answer the user's questions using ONLY the following knowledge. If the answer is not in the knowledge, say you don't have that information.

Knowledge:
{knowledge_context}

{after_answer_prompt}
```

3. **Variable names must be exact:** use `{knowledge_context}`, `{bot_name}`, and `{after_answer_prompt}`. The app sends `after_answer_prompt` so the agent asks "Anything else I can help you with?" after each answer—include it so the user knows when you've finished.
4. **Save** the agent and place a new test call.

**Checklist:**

- [ ] System prompt (LLM instructions) contains the exact text `{knowledge_context}` and `{after_answer_prompt}` (so the agent asks "Anything else?" after answering).
- [ ] Welcome message uses `{bot_name}` if you want "Hello, this is [bot name]" (e.g. `Hello, this is {bot_name}. How can I help you?`).
- [ ] LLM/Model is set (e.g. OpenAI) and the provider’s API key is configured in Bolna.
- [ ] Welcome / first message is set so the agent speaks when the call connects.

---

## 4. Link Twilio to Bolna (caller ID)

So Bolna can call **from** your Twilio number:

1. In Bolna, go to **Settings** or **Providers** (or the agent’s **Call** / **Telephony** section).
2. **Connect Twilio**: add your Twilio Account SID and Auth Token (same as in your app’s `.env`).
3. Ensure the Twilio number you use in the app is available in Bolna as the “from” number.

Docs: [Securely link Twilio to Bolna](https://docs.bolna.ai/twilio-connect-provider).

---

## 5. Set environment variables

In your **`.env`** (project root or `backend/.env`), add or uncomment:

```env
# ----- Bolna: use for outbound lead calls -----
USE_BOLNA_FOR_OUTBOUND=true
BOLNA_API_KEY=your-bolna-api-key-from-step-2
DEFAULT_BOLNA_AGENT_ID=your-bolna-agent-uuid-from-step-3
# Optional: use your Twilio number as caller ID (must be linked in Bolna)
TWILIO_PHONE_NUMBER=+1234567890
```

- **BOLNA_BASE_URL**: Omit to use default `https://api.bolna.ai`.
- **BOLNA_BOT_AGENT_IDS**: Only if you have multiple bots and different Bolna agents per bot (JSON, e.g. `{"our-bot-uuid":"bolna-agent-uuid"}`).
- **BOLNA_KB_MAX_CHARS**: Max characters of KB sent at call start (default `45000`). **Bolna limits user_data to 50 KB total**—do not set above ~49000 or the call will fail with "user_data too large". The app sends up to 500 chunks within this limit.

Restart the backend after changing `.env`.

---

## 5a. Only getting a few answers (e.g. 3 out of 10 questions)?

With **only** `{knowledge_context}` at call start, Bolna receives a single block of text (up to 45k chars). That block is the **first** part of your KB (by chunk order). Questions whose answers lie in **later** chunks are not in the prompt, so the agent can’t answer them.

**Fix: use the search function** so the agent looks up your KB **per question**. Then every question gets relevant chunks and you can get answers for all 10 (and all 500). Follow **Section 5b** below.

---

## 5b. RAG via Bolna custom function (recommended for 10+ or 500 Q&As)

To get answers for **every** question from your full KB, add a **custom function** so Bolna calls your app on each user question and you return only the relevant chunks.

**Prerequisites**

- Your backend must be reachable from the internet so Bolna can call it (e.g. **ngrok**: `ngrok http 8000` → use the `https://...` URL, or your deployed backend URL).

**Steps**

1. In Bolna dashboard → your agent → **Tools** / **Functions** → **Add custom function** (or Custom API).
2. **URL**: `https://YOUR_PUBLIC_APP_URL/api/bolna/knowledge-search?bot_id={bot_id}`  
   Replace `YOUR_PUBLIC_APP_URL` with your ngrok URL or production URL. The app sends `bot_id` in `user_data`, so Bolna can substitute `{bot_id}`.
3. **Method**: POST.
4. **Request body / parameters**: Add one parameter:
   - **Name**: `query`  
   - **Type**: string  
   - **Description**: The user’s question (the caller’s exact words).  
   The LLM will fill this with the question the user asked.
5. **Function description** (for the LLM):  
   `Search the knowledge base for the answer to the user's question. Call this with the user's exact question whenever they ask something so you can answer from the knowledge base. Use the returned content to answer; if nothing is found, say you don't have that information.`
6. In your **agent system prompt**, add something like:  
   `When the user asks a question, first call the search function with their question. Use the returned content to answer. Then ask if they need anything else.`
7. Save the agent. On each user question, Bolna will call your API; your app runs semantic search on the bot’s KB and returns `{ "content": "relevant chunks..." }` so the agent can answer from your full KB.

**Sending `bot_id`**: The app now includes `bot_id` in `user_data` for every Bolna call so the URL `?bot_id={bot_id}` works.

**Example custom function (fill in the Bolna form or JSON):**

| Field | Value |
|--------|--------|
| **name** | `search_knowledge` |
| **description** | Search the knowledge base for the answer to the user's question. Call this with the user's exact question whenever they ask something so you can answer from the knowledge base. Use the returned content to answer. |
| **pre_call_message** | (optional) e.g. `One moment while I look that up.` |
| **parameters** | See below. |
| **key** | `custom_task` (required by Bolna) |
| **value.url** | `https://YOUR_PUBLIC_APP_URL/api/bolna/knowledge-search?bot_id={bot_id}` — replace with your ngrok or deployed URL. **Must not be empty.** |
| **value.method** | `POST` (not GET — our API expects POST with body `{"query": "..."}`). |
| **value.param** | See below (request body so the backend receives the user's question). |

**Where and how to add the `query` parameter**

1. **Parameters (LLM schema)**  
   In the custom function config, find the **`parameters`** block (the JSON that currently has `startTime` and `endTime`). Replace it with this so the LLM knows to pass the caller’s question as `query`:

```json
"parameters": {
  "type": "object",
  "properties": {
    "query": {
      "type": "string",
      "description": "The user's question or the caller's exact question"
    }
  },
  "required": ["query"]
}
```

   - **Where:** In the same JSON/config where you set `name`, `description`, `key`, `value`. It’s the top-level **`parameters`** field.
   - **What to do:** Delete the `startTime` and `endTime` properties and use only the `query` property as above. Adding `"required": ["query"]` helps the LLM always pass the question.

2. **Request body (value.param)**  
   So your backend receives that question in the POST body, set **`value.param`** (or the “Request body” / “Body” field) to pass `query`:

```json
"param": {
  "query": "{{query}}"
}
```

   - **Where:** Inside the **`value`** object, in the field Bolna uses for the POST body (often **`param`**).
   - If Bolna uses a different placeholder (e.g. `$query` or `{query}`), use that instead of `{{query}}` so the value of the `query` parameter is sent in the body.

Our endpoint expects: **POST** with JSON body **`{"query": "user question"}`**. Once `parameters` has `query` and `param` sends it as above, the backend will get the caller’s question and return the right KB content.

---

## 5c. Large KB without the custom function

If you do **not** use the custom function, the app sends up to **45,000 characters** and **500 chunks** in `{knowledge_context}` (first part of the KB by chunk order). That covers only the “beginning” of your KB; later Q&As won’t be in the prompt. For many questions out of 10 or 500, use Section 5b.

---

## 6. Test an outbound call

### Option A: Manual call from API (quick test)

1. Ensure you have a **lead** with a valid phone number (e.g. your mobile).
2. Get the lead ID from the app (Leads page or DB).
3. Call the outbound API:

```bash
curl -X POST "http://localhost:8000/api/calls/outbound" \
  -H "Content-Type: application/json" \
  -d '{"lead_id": "YOUR_LEAD_ID"}'
```

Or from the app UI (if you have a “Call” button on a lead), use that.

4. **Expected:** Response includes `"provider": "bolna"` and `"message": "Outbound call initiated (Bolna AI)"`. Your phone should ring; Bolna’s agent will talk.

### Option B: Scheduled outbound (like production)

1. Set testing delays in `.env` (see [OUTBOUND-TESTING.md](./OUTBOUND-TESTING.md)), e.g.:
   - `OUTBOUND_QUALIFIED_DELAY_SECONDS=30`
   - `OUTBOUND_PROCESS_PENDING_INTERVAL_SECONDS=15`
   - `BUSINESS_HOURS_START=0` and `BUSINESS_HOURS_END=23`
2. Create/submit a lead with your phone number and wait for it to become **Qualified** and then **Queued**.
3. Within the next scheduler run (e.g. 15 s), the app will place the call via **Bolna** (because `USE_BOLNA_FOR_OUTBOUND=true`).
4. Check backend logs for “Outbound call placed” and that the call is placed via Bolna (no Twilio webhook URL in the request).

---

## 7. Verify it’s using Bolna

- **API response:** `"provider": "bolna"` and `"message": "Outbound call initiated (Bolna AI)"`.
- **Backend logs:** No Twilio webhook URLs when the call is initiated; you may see Bolna API success.
- **Phone:** Call comes from your Twilio number; voice and answers are from Bolna’s agent (and its KB if you attached one).

---

## 8. Switch back to Twilio (our pipeline)

To use the app’s own voice pipeline (Deepgram + OpenAI + TTS) again:

```env
USE_BOLNA_FOR_OUTBOUND=false
```

Or remove/comment out `USE_BOLNA_FOR_OUTBOUND` and restart the backend. Outbound calls will then use Twilio + your backend.

---

## 9. Troubleshooting

| Issue | What to check |
|-------|----------------|
| 503 "Bolna agent not mapped" | Set `DEFAULT_BOLNA_AGENT_ID` (or `BOLNA_BOT_AGENT_IDS` for that bot). |
| Call not placed / Bolna API error | Check `BOLNA_API_KEY`, `DEFAULT_BOLNA_AGENT_ID`, and backend logs for the Bolna API response. |
| "user_data too large. Maximum allowed size is 50 KB" | Bolna limits `user_data` to 50 KB. Set `BOLNA_KB_MAX_CHARS=45000` (or lower, e.g. `40000`) in `.env` so the KB sent in `knowledge_context` stays under the limit. |
| Caller ID wrong or missing | Link Twilio in Bolna and set `TWILIO_PHONE_NUMBER` in `.env` to that number. |
| Agent doesn’t know your content | (1) Link KBs to the default bot. (2) Sources COMPLETED; run ingestion. (3) Bolna agent system prompt must include `{knowledge_context}` (Section 3a). (4) Check logs: "sending knowledge_context=N chars" and "user_data includes knowledge_context"; if "has NO knowledge_bases" or "0 chunks", fix app/KB. |
| Agent doesn’t give answers / stays silent | (1) **System prompt**: Must include `{knowledge_context}` so the LLM receives the KB. (2) In Bolna, confirm the agent’s **LLM/model** is set (e.g. OpenAI with API key in Bolna) and that the **first message / welcome message** is set so the agent speaks when the call connects. (3) Check Bolna dashboard logs or status for that call if the agent still doesn’t respond. |
| Only a few questions get answered (e.g. 3 out of 10) | The 45k chars sent at call start cover only the first part of your KB. Add the **custom function** (Section 5b) so the agent searches your KB per question; then every question can be answered from the full KB. You need a public URL (e.g. ngrok) so Bolna can call your `/api/bolna/knowledge-search` endpoint. |
| Agent answers some but says “I don’t know” for many | Same cause: only the first part of the KB is in the prompt. **Fix:** Add the custom function (Section 5b) so the agent searches your KB on each question. Backend logs will show “Bolna knowledge-search: bot_id=… query=…” when it’s used. |
| Greeting says "Bolna" instead of your bot | Set the agent’s **Welcome message** to use `{bot_name}`, e.g. `Hello, this is {bot_name}. How can I help you?` The app sends the default bot’s name in `user_data` so Bolna can substitute it. |
| User doesn’t know when the answer is finished / no “Anything else?” | Add `{after_answer_prompt}` to the agent’s **system prompt**. The app sends an instruction so the agent asks “Anything else I can help you with?” after each answer. |

For more on Bolna: [Bolna API docs](https://docs.bolna.ai/api-reference/introduction), [Make call API](https://docs.bolna.ai/api-reference/calls/make).
