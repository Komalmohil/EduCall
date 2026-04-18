# Testing Langfuse tracing and cost

## 1. Set environment variables

In `backend/.env` (or your deployment env), ensure:

```env
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_BASE_URL=https://cloud.langfuse.com
```

(Use your real Langfuse project keys and base URL.)

## 2. Start the backend

```bash
cd backend
# If using Docker:
# docker compose up -d

# Or run locally:
# python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## 3. Quick connectivity test

Check that Langfuse is configured and optionally send a test trace:

```bash
# Config + flush only (no new trace)
curl "http://localhost:8000/api/debug/langfuse"

# Send one test span and flush (good to verify ingestion)
curl "http://localhost:8000/api/debug/langfuse?test_trace=true"
```

Expected: JSON with `langfuse_configured: true`, `flush_called: true`, and if you used `?test_trace=true`, `test_trace_sent: true`. Then open your Langfuse project → **Traces** and you should see a trace named `debug-test-trace`.

## 4. Test LLM traces and cost

To get **generations** with **model + usage** (so cost appears in Langfuse):

1. **Chat (recommended)**  
   - Open your app’s chat UI, pick a bot, send a message (e.g. “Hello”).  
   - This creates an `agent_turn` span and nested `openai_generate` (and possibly `openai_embed`) with usage.

2. **Optional: API**  
   - If you have a REST/WebSocket endpoint that triggers the orchestrator/LLM, call it once.

Then:

```bash
# Flush so pending traces are sent
curl "http://localhost:8000/api/debug/langfuse"
```

In Langfuse:

- Go to **Traces** and click a trace (e.g. the one named `agent_turn`).
- **Important:** Cost is **not** shown on the top-level trace row (`agent_turn`). It is shown on **child** observations of type generation/embedding.
- **Expand the trace** (open the tree): you should see child nodes such as `openai_generate` and `openai_embed`.
- **Click one of those child observations** (e.g. `openai_generate`). In the right-hand detail panel, check **Model**, **Usage** (tokens), and **Cost**. Cost appears there (and in the Home dashboard aggregates), not on the parent `agent_turn` span.

## 5. If cost is missing

- In Langfuse: **Settings → Models** and ensure the model (e.g. `gpt-4-turbo-preview`) has a **Match pattern** that matches what we send (e.g. `gpt-4-turbo-preview`) and **Pricing** (input/output) is set.
- Our code sends `model`, `usage_details`, and `cost_details` on each generation so cost appears even without a model definition; Langfuse can also infer cost from usage + model pricing.
- **Debug:** Set `LANGFUSE_DEBUG_COST=1` in your env and trigger a chat/embed; check backend logs for `Langfuse usage/cost update failed` to see if the SDK accepted the update. The code tries several ways to update the current generation (client method, module-level, `get_current_observation`, and context fallback) so it works across Langfuse SDK 2.x and 3.x.

## 6. Summary

| Step | What to do |
|------|------------|
| 1 | Set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` in `backend/.env` |
| 2 | Start backend (Docker or uvicorn) |
| 3 | `curl "http://localhost:8000/api/debug/langfuse?test_trace=true"` → check JSON and Langfuse Traces for `debug-test-trace` |
| 4 | Send one chat message in the app, then `curl "http://localhost:8000/api/debug/langfuse"` to flush |
| 5 | In Langfuse Traces, open the trace → check Generations have Model, Usage, and Cost |
