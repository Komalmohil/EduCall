"""OpenAI LLM provider implementation."""

import asyncio
import json
import logging
import os
import time
from typing import List, Dict, Any, Optional, AsyncGenerator

import tiktoken

# Use plain OpenAI client so we control a single generation span and set usage/cost directly.
# (Langfuse's AsyncOpenAI can create a second span and "current" observation is ambiguous.)
from openai import AsyncOpenAI

from app.llm.base import LLMProvider, LLMResponse, Message, ToolDefinition, ToolCall
from app.config import settings

try:
    from langfuse import observe
except ImportError:
    try:
        from langfuse.decorators import observe
    except ImportError:
        def observe(*args, **kwargs):
            def decorator(f):
                return f
            return decorator


def _flush_langfuse_background() -> None:
    """Flush Langfuse in a daemon thread so traces are sent soon without blocking (avoids adding latency on API errors)."""
    try:
        from app.langfuse_ref import get_langfuse_client, _flush_sync
        import threading
        c = get_langfuse_client()
        if c is not None:
            t = threading.Thread(target=_flush_sync, args=(c,), daemon=True)
            t.start()
    except Exception:
        pass


def _start_generation_span(name: str, model: Optional[str] = None):
    """Start a Langfuse generation span with model set so cost can match (e.g. gpt-4-turbo-preview). Returns context manager or None."""
    try:
        from app.langfuse_ref import get_langfuse_client
        client = get_langfuse_client()
        if client is None:
            return None
        obs = getattr(client, "start_as_current_observation", None) or getattr(client, "trace", None)
        if not obs:
            return None
        kwargs = {"as_type": "generation", "name": name}
        if model:
            kwargs["model"] = model
        ctx = obs(**kwargs)
        # Some SDK versions return StatefulTraceClient instead of a context manager
        if not hasattr(ctx, "__enter__") or not hasattr(ctx, "__exit__"):
            return None
        return ctx
    except Exception:
        return None


class _GenerationSpanContext:
    """Context manager that yields the generation object when available so we can call gen.update() for usage/cost."""

    def __init__(self, name: str, model: Optional[str] = None):
        self._ctx = _start_generation_span(name, model)
        self._gen = None

    def __enter__(self):
        if self._ctx is not None:
            self._gen = self._ctx.__enter__()
        return self._gen

    def __exit__(self, *args):
        if self._ctx is not None:
            return self._ctx.__exit__(*args)
        return False


# USD per token for known models (so we can send cost_details and Langfuse shows cost even if model match fails)
_LANGFUSE_COST_PER_TOKEN: Dict[str, tuple] = {
    "gpt-4-turbo-preview": (1e-5, 3e-5),   # input, output
    "gpt-4-turbo": (1e-5, 3e-5),
    "gpt-4o": (2.5e-5, 1e-4),
    "gpt-4o-mini": (1.5e-6, 6e-6),
    "gpt-4": (3e-5, 6e-5),
    "gpt-3.5-turbo": (5e-7, 1.5e-6),
    "text-embedding-3-small": (1e-7, 0.0),
    "text-embedding-3-large": (13e-8, 0.0),
    "text-embedding-ada-002": (1e-7, 0.0),
}


def _cost_details_for_usage(model: Optional[str], usage: Optional[Dict[str, int]]) -> Optional[Dict[str, float]]:
    """Compute cost_details (USD) for Langfuse from model + usage. Returns None if unknown model or no usage."""
    if not usage:
        return None
    prompt = usage.get("prompt_tokens", 0) or usage.get("input", 0)
    completion = usage.get("completion_tokens", 0) or usage.get("output", 0)
    if prompt == 0 and completion == 0:
        return None
    model_key = (model or "").strip().lower()
    for key, (in_p, out_p) in _LANGFUSE_COST_PER_TOKEN.items():
        if key in model_key or model_key in key:
            inp_cost = prompt * in_p
            out_cost = completion * out_p
            return {"input": inp_cost, "output": out_cost, "total": inp_cost + out_cost}
    return None


def _update_generation(
    generation,
    *,
    model: Optional[str] = None,
    usage: Optional[Dict[str, int]] = None,
) -> None:
    """Update a generation span with model, usage, and cost_details so Langfuse shows cost."""
    if not hasattr(generation, "update"):
        return
    kwargs = {}
    if model:
        kwargs["model"] = model
    if usage:
        prompt = usage.get("prompt_tokens", 0)
        completion = usage.get("completion_tokens", 0)
        total = usage.get("total_tokens", 0) or (prompt + completion)
        kwargs["usage_details"] = {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": total,
            "input": prompt,
            "output": completion,
            "total": total,
        }
        cost = _cost_details_for_usage(model, usage)
        if cost:
            kwargs["cost_details"] = cost
    if kwargs:
        try:
            generation.update(**kwargs)
        except Exception:
            pass


def _build_usage_cost_kwargs(
    model: Optional[str],
    usage: Optional[Dict[str, int]],
) -> Dict[str, Any]:
    """Build usage_details and cost_details for Langfuse (OpenAI-compatible keys)."""
    kwargs: Dict[str, Any] = {}
    if model:
        kwargs["model"] = model
    if usage:
        prompt = usage.get("prompt_tokens", 0) or usage.get("input", 0)
        completion = usage.get("completion_tokens", 0) or usage.get("output", 0)
        total = usage.get("total_tokens", 0) or (prompt + completion)
        kwargs["usage_details"] = {
            "input": prompt,
            "output": completion,
            "total": total,
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": total,
        }
        cost = _cost_details_for_usage(model, usage)
        if cost:
            kwargs["cost_details"] = cost
    return kwargs


def _update_current_generation_usage(
    *,
    model: Optional[str] = None,
    usage: Optional[Dict[str, int]] = None,
) -> None:
    """Update the current Langfuse generation with usage, model, and cost_details so cost is shown."""
    if not usage and not model:
        return
    kwargs = _build_usage_cost_kwargs(model, usage)
    if not kwargs:
        return
    _debug = os.environ.get("LANGFUSE_DEBUG_COST", "").strip().lower() in ("1", "true", "yes")

    try:
        # 1) v2 API: langfuse_context.update_current_observation(...) – required for cost with @observe in SDK < 3
        for module_path in ("langfuse.decorators", "langfuse.context"):
            try:
                import importlib
                mod = importlib.import_module(module_path)
                ctx = getattr(mod, "langfuse_context", None)
                if ctx is None:
                    continue
                update_fn = getattr(ctx, "update_current_observation", None)
                if update_fn and callable(update_fn):
                    update_fn(**kwargs)
                    return
            except Exception:
                continue

        from app.langfuse_ref import get_langfuse_client
        client = get_langfuse_client()
        if client is None:
            if _debug:
                logger.debug("Langfuse: no client; skipping usage/cost update")
            return

        # 2) Client method (v3: update_current_generation / update_current_observation)
        update_fn = getattr(client, "update_current_generation", None) or getattr(
            client, "update_current_observation", None
        )
        if update_fn and callable(update_fn):
            update_fn(**kwargs)
            return

        # 3) Module-level (v3 may expose on langfuse module)
        try:
            import langfuse as lf
            update_fn = getattr(lf, "update_current_generation", None) or getattr(lf, "update_current_observation", None)
            if update_fn and callable(update_fn):
                update_fn(**kwargs)
                return
        except Exception:
            pass

        # 4) Get current observation from client and call .update()
        get_obs = getattr(client, "get_current_observation", None)
        if callable(get_obs):
            obs = get_obs()
            if obs is not None and hasattr(obs, "update"):
                obs.update(**kwargs)
                return

        # 5) Fallback: get current observation from context and call .update()
        _update_current_observation_fallback(**kwargs)
    except Exception as e:
        if _debug:
            logger.debug("Langfuse usage/cost update failed: %s", e, exc_info=True)
        pass


def _update_current_observation_fallback(**kwargs: Any) -> None:
    """Try to update current observation via langfuse_context (if the SDK exposes it)."""
    for module_path in ("langfuse.decorators", "langfuse.context"):
        try:
            import importlib
            mod = importlib.import_module(module_path)
            ctx = getattr(mod, "langfuse_context", None)
            if ctx is None:
                continue
            obs = getattr(ctx, "get_current_observation", None)
            if callable(obs):
                obs = obs()
            if obs is None:
                obs = getattr(ctx, "current_observation", None)
            if obs is not None and hasattr(obs, "update"):
                obs.update(**kwargs)
                return
        except Exception:
            continue


logger = logging.getLogger(__name__)

# Max retries and backoff (seconds) for 429 rate limit
OPENAI_RATE_LIMIT_RETRIES = 3
OPENAI_RATE_LIMIT_BACKOFF = (1.0, 2.0, 4.0)

# Sliding window for RPM (seconds)
RPM_WINDOW_SECONDS = 60.0


def _is_rate_limit_error(e: Exception) -> bool:
    """True if the exception is a 429 / rate limit from OpenAI."""
    code = getattr(e, "status_code", None)
    if code == 429:
        return True
    s = str(e).lower()
    return "429" in str(e) or "rate limit" in s or "rate_limit" in s


def _is_insufficient_quota_error(e: Exception) -> bool:
    """True if the error is quota exceeded (do not retry; fail fast)."""
    return "insufficient_quota" in str(e).lower()


class OpenAIProvider(LLMProvider):
    """OpenAI API provider implementation."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        embedding_model: Optional[str] = None,
    ):
        self.api_key = api_key or settings.openai_api_key
        self.model = model or settings.openai_model
        self.embedding_model = embedding_model or settings.openai_embedding_model

        self.client = AsyncOpenAI(api_key=self.api_key)

        # Concurrency cap: max simultaneous chat requests (reduces 429 under load)
        max_concurrent = getattr(settings, "openai_max_concurrent_requests", 0) or 0
        self._concurrency_semaphore = asyncio.Semaphore(max_concurrent) if max_concurrent > 0 else None

        # Optional: max requests per minute (sliding window)
        self._rpm_limit = getattr(settings, "openai_requests_per_minute", 0) or 0
        self._rpm_timestamps: List[float] = []
        self._rpm_lock = asyncio.Lock() if self._rpm_limit > 0 else None

        # Token counter
        try:
            self.encoder = tiktoken.encoding_for_model(self.model)
        except KeyError:
            self.encoder = tiktoken.get_encoding("cl100k_base")

    async def _acquire_rate_limit(self) -> None:
        """Wait until we're under concurrency and RPM limits, then record a request start."""
        if self._concurrency_semaphore is not None:
            await self._concurrency_semaphore.acquire()
        if self._rpm_lock is None:
            return
        async with self._rpm_lock:
            now = time.monotonic()
            # Drop timestamps outside the window
            self._rpm_timestamps = [t for t in self._rpm_timestamps if now - t < RPM_WINDOW_SECONDS]
            while len(self._rpm_timestamps) >= self._rpm_limit:
                # Wait until oldest request exits the window
                wait = RPM_WINDOW_SECONDS - (now - self._rpm_timestamps[0])
                if wait > 0:
                    logger.debug("OpenAI RPM limit: waiting %.1fs", wait)
                    await asyncio.sleep(wait)
                now = time.monotonic()
                self._rpm_timestamps = [t for t in self._rpm_timestamps if now - t < RPM_WINDOW_SECONDS]
            self._rpm_timestamps.append(now)

    def _release_concurrency(self) -> None:
        """Release the concurrency semaphore after a request finishes."""
        if self._concurrency_semaphore is not None:
            self._concurrency_semaphore.release()

    def _format_messages(self, messages: List[Message]) -> List[Dict]:
        """Convert Message objects to OpenAI format."""
        formatted = []
        for msg in messages:
            formatted_msg = {
                "role": msg.role,
                "content": msg.content,
            }
            if msg.name:
                formatted_msg["name"] = msg.name
            if msg.tool_calls:
                formatted_msg["tool_calls"] = msg.tool_calls
            if msg.tool_call_id:
                formatted_msg["tool_call_id"] = msg.tool_call_id
            formatted.append(formatted_msg)
        return formatted

    def _format_tools(self, tools: List[ToolDefinition]) -> List[Dict]:
        """Convert ToolDefinition objects to OpenAI format."""
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in tools
        ]

    def _parse_tool_calls(self, tool_calls) -> List[ToolCall]:
        """Parse OpenAI tool calls to ToolCall objects."""
        if not tool_calls:
            return []
        
        parsed = []
        for tc in tool_calls:
            try:
                arguments = json.loads(tc.function.arguments)
            except json.JSONDecodeError:
                arguments = {}
            
            parsed.append(ToolCall(
                id=tc.id,
                name=tc.function.name,
                arguments=arguments,
            ))
        return parsed

    @observe(name="openai_generate", as_type="generation")
    async def generate(
        self,
        messages: List[Message],
        tools: Optional[List[ToolDefinition]] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> LLMResponse:
        """Generate from OpenAI. Traced as generation; usage/cost set via update_current_observation (v2) or update_current_generation (v3)."""
        request_params = {
            "model": kwargs.get("model") or self.model,
            "messages": self._format_messages(messages),
            "temperature": temperature,
        }
        if max_tokens:
            request_params["max_tokens"] = max_tokens
        if tools:
            request_params["tools"] = self._format_tools(tools)

        await self._acquire_rate_limit()
        try:
            last_error = None
            for attempt in range(OPENAI_RATE_LIMIT_RETRIES):
                try:
                    response = await self.client.chat.completions.create(**request_params)
                    break
                except Exception as e:
                    last_error = e
                    # Quota exceeded: fail fast so user gets fallback message quickly (no retries)
                    if _is_insufficient_quota_error(e):
                        logger.warning("OpenAI insufficient_quota (429), not retrying: %s", e)
                        raise
                    if attempt < OPENAI_RATE_LIMIT_RETRIES - 1 and _is_rate_limit_error(e):
                        delay = OPENAI_RATE_LIMIT_BACKOFF[attempt]
                        logger.warning("OpenAI rate limit (429), retry %s/%s in %ss: %s", attempt + 1, OPENAI_RATE_LIMIT_RETRIES, delay, e)
                        await asyncio.sleep(delay)
                    else:
                        raise

            choice = response.choices[0]
            message = choice.message

            _update_current_generation_usage(
                model=response.model,
                usage=(
                    {
                        "prompt_tokens": response.usage.prompt_tokens,
                        "completion_tokens": response.usage.completion_tokens,
                        "total_tokens": response.usage.total_tokens,
                    }
                    if response.usage else None
                ),
            )

            _flush_langfuse_background()
            return LLMResponse(
                content=message.content or "",
                tool_calls=self._parse_tool_calls(message.tool_calls),
                finish_reason=choice.finish_reason,
                usage={
                    "prompt_tokens": response.usage.prompt_tokens,
                    "completion_tokens": response.usage.completion_tokens,
                    "total_tokens": response.usage.total_tokens,
                } if response.usage else None,
                model=response.model,
            )
        finally:
            self._release_concurrency()

    @observe(name="openai_stream", as_type="generation")
    async def stream(
        self,
        messages: List[Message],
        tools: Optional[List[ToolDefinition]] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> AsyncGenerator[str, None]:
        """Stream from OpenAI. Traced as generation; usage/cost set via update_current_observation (v2) or update_current_generation (v3)."""
        request_params = {
            "model": kwargs.get("model") or self.model,
            "messages": self._format_messages(messages),
            "temperature": temperature,
            "stream": True,
        }
        try:
            request_params["stream_options"] = {"include_usage": True}
        except TypeError:
            pass
        if max_tokens:
            request_params["max_tokens"] = max_tokens
        if tools:
            request_params["tools"] = self._format_tools(tools)

        stream_usage: Optional[Dict[str, int]] = None
        stream_model: Optional[str] = None

        await self._acquire_rate_limit()
        try:
            last_error = None
            for attempt in range(OPENAI_RATE_LIMIT_RETRIES):
                try:
                    stream = await self.client.chat.completions.create(**request_params)
                    break
                except Exception as e:
                    last_error = e
                    if _is_insufficient_quota_error(e):
                        logger.warning("OpenAI insufficient_quota (429) on stream, not retrying: %s", e)
                        raise
                    if attempt < OPENAI_RATE_LIMIT_RETRIES - 1 and _is_rate_limit_error(e):
                        delay = OPENAI_RATE_LIMIT_BACKOFF[attempt]
                        logger.warning("OpenAI rate limit (429) on stream, retry %s/%s in %ss: %s", attempt + 1, OPENAI_RATE_LIMIT_RETRIES, delay, e)
                        await asyncio.sleep(delay)
                    else:
                        raise

            async for chunk in stream:
                if getattr(chunk, "usage", None):
                    u = chunk.usage
                    stream_usage = {
                        "prompt_tokens": getattr(u, "prompt_tokens", 0),
                        "completion_tokens": getattr(u, "completion_tokens", 0),
                        "total_tokens": getattr(u, "total_tokens", 0),
                    }
                if getattr(chunk, "model", None):
                    stream_model = chunk.model
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        finally:
            if stream_usage or stream_model:
                _update_current_generation_usage(model=stream_model or self.model, usage=stream_usage)
            self._release_concurrency()
            _flush_langfuse_background()

    @observe(name="openai_embed", as_type="generation")
    async def embed(
        self,
        texts: List[str],
        **kwargs,
    ) -> List[List[float]]:
        """Embed with OpenAI. Traced as generation; usage/cost set via update_current_observation (v2) or update_current_generation (v3)."""
        response = await self.client.embeddings.create(
            model=self.embedding_model,
            input=texts,
        )
        resp_model = getattr(response, "model", None) or self.embedding_model
        if getattr(response, "usage", None):
            u = response.usage
            usage_dict = {
                "prompt_tokens": getattr(u, "prompt_tokens", 0) or getattr(u, "total_tokens", 0),
                "completion_tokens": 0,
                "total_tokens": getattr(u, "total_tokens", 0) or getattr(u, "prompt_tokens", 0),
            }
        else:
            usage_dict = None
        _update_current_generation_usage(model=resp_model, usage=usage_dict)
        _flush_langfuse_background()
        return [item.embedding for item in response.data]

    def count_tokens(self, text: str) -> int:
        """Count tokens using tiktoken."""
        return len(self.encoder.encode(text))


class OpenAIVoiceProvider:
    """OpenAI provider for text-to-speech."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or settings.openai_api_key
        self.client = AsyncOpenAI(api_key=self.api_key)

    async def text_to_speech(
        self,
        text: str,
        voice: str = "nova",
        model: str = "tts-1",
        response_format: str = "mp3",
    ) -> bytes:
        """Convert text to speech using OpenAI TTS."""
        response = await self.client.audio.speech.create(
            model=model,
            voice=voice,
            input=text,
            response_format=response_format,
        )
        
        return response.content

    async def speech_to_text(
        self,
        audio_file,
        model: str = "whisper-1",
        language: Optional[str] = None,
    ) -> str:
        """Convert speech to text using OpenAI Whisper."""
        params = {
            "model": model,
            "file": audio_file,
        }
        if language:
            params["language"] = language
        
        response = await self.client.audio.transcriptions.create(**params)
        return response.text
