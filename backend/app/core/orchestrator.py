"""Conversation orchestrator - the brain of the AI agent."""

import asyncio
import json
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, Callable, List, Tuple

from sqlalchemy import select
from sqlalchemy.exc import OperationalError, ResourceClosedError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation, Message, ConversationState as DBConversationState
from app.models.lead import Lead
from app.models.bot import Bot, FineTuneEntry, FineTuneStatus, PromptType
from app.core.state_machine import (
    ConversationStateMachine,
    ConversationState,
    determine_trigger,
    is_escalation_affirmative_reply,
)
from app.core.bot_prompts import get_bot_prompt_content
from app.core.tools import get_conversation_tools, execute_tool
from app.llm.factory import get_llm_provider
from app.llm.base import Message as LLMMessage, ToolDefinition
from app.rag.retriever import get_context_for_query, check_knowledge_exists
from app.config import settings
from app.cache.redis_cache import get_response_cached, set_response_cached


class ConversationOrchestrator:
    """
    Orchestrates the conversation flow between user and AI.
    
    Responsibilities:
    - Manage conversation state
    - Process user messages
    - Generate AI responses using LLM
    - Execute tools (RAG search, booking, etc.)
    - Handle qualification flow
    - Trigger escalation when needed
    """

    def __init__(
        self,
        conversation: Conversation,
        db: AsyncSession,
        send_callback: Callable[[Dict], Any],
    ):
        self.conversation = conversation
        self.db = db
        self.send_callback = send_callback
        self.llm = get_llm_provider()
        self.tools = get_conversation_tools()
        # Cache ids to avoid lazy-loading expired ORM attributes after tool execution (MissingGreenlet)
        self._conversation_id = str(conversation.id)
        self._bot_id = conversation.bot_id
        self._lead_id = conversation.lead_id
        # Cache bot -> KB IDs for the lifetime of this orchestrator (avoids DB round-trip every turn)
        self._cached_kb_ids: Optional[List[str]] = None

        # Initialize state machine
        initial_state = ConversationState(conversation.state.value) if conversation.state else ConversationState.GREETING
        self.state_machine = ConversationStateMachine(initial_state)
        
        # Message history for LLM context
        self.messages: List[LLMMessage] = []
        
        # Qualification tracking
        self.qualification_data = conversation.qualification_data or {}
        # Admissions qualification: keep fields generic enough to work across colleges/universities.
        # These keys map to qualification_data and are later summarized in _generate_summary().
        self.qualification_questions = [
            ("program_interest", "Which program are you interested in (course/degree and specialization, if any)?"),
            ("intake", "Which intake/term are you aiming for (e.g., Fall 2026)?"),
            ("education_level", "What is your current/most recent education (e.g., 12th grade, bachelor's, master's)?"),
            ("graduation_year", "What year did you graduate (or when will you graduate)?"),
            ("location_preference", "Which campus/location (or online) are you considering?"),
            ("budget_range", "Do you have a budget range in mind for tuition and fees?"),
        ]
        self.current_question_index = conversation.qualification_step or 0

    async def _send(self, msg: Dict) -> None:
        """Send message to client; supports both sync and async send_callback."""
        r = self.send_callback(msg)
        if asyncio.iscoroutine(r):
            await r

    async def get_greeting_text(self) -> str:
        """Return the greeting text for this conversation (from bot's prompt panel or default). Used by voice handlers."""
        return await get_bot_prompt_content(
            self.db, self._bot_id, PromptType.GREETING
        )

    async def send_greeting(self):
        """Send the initial greeting message (from bot's prompt panel or default)."""
        greeting = await self.get_greeting_text()
        await self._send_assistant_message(greeting)
        await self._save_message("assistant", greeting)
        if (greeting or "").strip():
            self.messages.append(LLMMessage(role="assistant", content=greeting.strip()))

    async def process_user_message(
        self,
        content: str,
        metadata: Optional[Dict] = None,
        *,
        user_message_already_saved: bool = False,
        connection_open_time: Optional[float] = None,
        stream: bool = True,
    ):
        """
        Process a user message and generate a response.
        
        Args:
            content: User message content
            metadata: Optional metadata (source, page_url, etc.)
            user_message_already_saved: If True, caller has already persisted the user message (avoids duplicate in DB).
            connection_open_time: Optional time.monotonic() when WebSocket connected (for chat timing logs).
        """
        turn_start = time.monotonic()
        _chat_log = logging.getLogger("chat_timing")
        since_conn = (turn_start - connection_open_time) if connection_open_time is not None else None
        if _chat_log.isEnabledFor(logging.INFO) and connection_open_time is not None:
            _chat_log.info(
                "CHAT [chat] user said (since_connection=%.2fs): %s",
                since_conn,
                (content or "")[:200],
            )
        # Save user message only if caller has not already saved it (e.g. websocket saves before calling us)
        if not user_message_already_saved:
            await self._save_message("user", content)
        
        # Add to LLM context
        self.messages.append(LLMMessage(role="user", content=content))
        
        # Send typing indicator
        await self._send({"type": "typing", "typing": True})
        
        # Determine state transition
        trigger = determine_trigger(
            content,
            self.state_machine.current_state,
            qualification_complete=self._is_qualification_complete(),
        )
        # LLM may ask "Reply Yes to confirm" while state is still ANSWERING/QUALIFYING (no request_human
        # keyword match, e.g. typos) — treat an affirmative reply as confirm_escalation anyway.
        last_assistant = self._last_assistant_content_before_current_user()
        if (
            trigger != "decline_escalation"
            and self._assistant_asked_human_transfer_confirm(last_assistant)
            and is_escalation_affirmative_reply(content)
        ):
            trigger = "confirm_escalation"

        # Perform transition if valid
        new_state = self.state_machine.transition(trigger)
        if new_state:
            await self._update_conversation_state(new_state)
            await self._send({
                "type": "state_change",
                "state": new_state.value,
            })
        
        # User confirmed human transfer — queue escalation without relying on the LLM (avoids confirmation loops).
        if trigger == "confirm_escalation":
            await self._send({"type": "typing", "typing": False})
            pre_sent, escalation_tell, _ = await self._trigger_escalation(
                "User requested human agent"
            )
            response = (
                pre_sent
                if pre_sent is not None
                else (
                    escalation_tell
                    or "I'm connecting you with a team member now. They'll be with you shortly."
                )
            )
            streamed = False
        else:
            # Generate response (if user declined booking we transitioned to ANSWERING; send short ack and skip RAG)
            response, streamed = await self._generate_response(
                content,
                decline_booking_ack=(trigger == "decline_booking"),
                decline_escalation_ack=(trigger == "decline_escalation"),
                connection_open_time=connection_open_time,
                turn_start=turn_start,
                stream=stream,
            )

        # Keep LLM history alternating user/assistant
        reply_text = (response or "").strip() if isinstance(response, str) else ""
        if reply_text:
            self.messages.append(LLMMessage(role="assistant", content=reply_text))
        
        # Stop typing
        await self._send({"type": "typing", "typing": False})
        
        if _chat_log.isEnabledFor(logging.INFO) and connection_open_time is not None:
            turn_total = time.monotonic() - turn_start
            since_conn_end = time.monotonic() - connection_open_time
            _chat_log.info(
                "TURN_DONE [chat] since_connection=%.2fs turn_total=%.2fs",
                since_conn_end,
                turn_total,
            )
        
        # Send response (when streamed we already sent chunks + stream_end, so skip full message to avoid one big UI update).
        # confirm_escalation: dup/inactive already got _send_assistant_message inside _trigger_escalation; new escalation uses
        # WebSocket type=escalation — avoid duplicate assistant bubbles for that path.
        if not streamed and trigger != "confirm_escalation":
            await self._send_assistant_message(response)
        try:
            await self._save_message("assistant", response)
        except (OperationalError, ResourceClosedError) as e:
            logging.getLogger(__name__).warning(
                "Could not persist assistant message (connection/session); chat can continue: %s",
                e,
            )
            try:
                await self.db.rollback()
            except Exception:
                pass

    def _last_assistant_content_before_current_user(self) -> Optional[str]:
        """Last assistant text in history before the user message we just appended (for contextual triggers)."""
        for m in reversed(self.messages[:-1]):
            if getattr(m, "role", None) == "assistant" and getattr(m, "content", None):
                return (m.content or "").strip()
        return None

    @staticmethod
    def _assistant_asked_human_transfer_confirm(assistant_text: Optional[str]) -> bool:
        if not assistant_text:
            return False
        t = assistant_text.lower()
        if (
            "reply yes to confirm" in t
            or "reply **yes** to confirm" in t
            or "say yes to confirm" in t
        ):
            return True
        if "confirm" in t and "yes" in t:
            if (
                "reply yes" in t
                or "say yes" in t
                or "**yes**" in t
                or "yes to confirm" in t
            ) and (
                "team member" in t
                or "representative" in t
                or "human agent" in t
                or "connect you" in t
                or "transfer" in t
            ):
                return True
        return False

    def _sanitize_messages_for_api(self, messages: List[LLMMessage]) -> List[LLMMessage]:
        """
        Ensure every 'tool' message is preceded by an assistant message with tool_calls.
        OpenAI rejects requests where a tool message appears without a preceding tool_calls.
        This can happen when we take a slice like messages[-15:] and the slice starts with
        tool results (the assistant message with tool_calls was cut off).
        """
        out: List[LLMMessage] = []
        for i, msg in enumerate(messages):
            if msg.role == "tool":
                prev = out[-1] if out else None
                if prev is None or not (prev.role == "assistant" and prev.tool_calls):
                    continue  # drop orphaned tool message
            out.append(msg)
        return out

    async def _get_bot_knowledge_base_ids(self):
        """Resolve this conversation's bot -> linked knowledge base IDs. Returns None for 'search all', [] when bot has no KBs. Cached per orchestrator to avoid DB round-trip every turn."""
        if not self._bot_id:
            return None
        if self._cached_kb_ids is not None:
            return self._cached_kb_ids
        from sqlalchemy.orm import selectinload
        bot_result = await self.db.execute(
            select(Bot).options(selectinload(Bot.knowledge_bases)).where(Bot.id == self._bot_id)
        )
        bot = bot_result.scalar_one_or_none()
        if not bot or not getattr(bot, "knowledge_bases", None):
            self._cached_kb_ids = []
            return []
        self._cached_kb_ids = [str(kb.id) for kb in bot.knowledge_bases]
        return self._cached_kb_ids

    def set_cached_knowledge_base_ids(self, ids: Optional[List[str]]) -> None:
        """Set preloaded KB IDs (e.g. from parallel preload at connection/greeting time). Saves a DB round-trip on first user message."""
        self._cached_kb_ids = ids

    async def _generate_response(
        self,
        user_message: str,
        *,
        decline_booking_ack: bool = False,
        decline_escalation_ack: bool = False,
        connection_open_time: Optional[float] = None,
        turn_start: Optional[float] = None,
        stream: bool = True,
    ) -> Tuple[str, bool]:
        """Generate an AI response. Returns (content, streamed). When streamed=True, chunks + stream_end already sent."""
        _chat_log = logging.getLogger("chat_timing")
        def _since_conn() -> float:
            return (time.monotonic() - connection_open_time) if connection_open_time is not None else 0.0
        def _log_timing(phase: str, elapsed: float) -> None:
            if _chat_log.isEnabledFor(logging.INFO) and connection_open_time is not None:
                _chat_log.info("TIMING [chat] since_connection=%.2fs | %s=%.2fs", _since_conn(), phase, elapsed)

        if decline_booking_ack:
            return ("No problem. What would you like to know?", False)
        if decline_escalation_ack:
            return ("No problem. I'll keep helping you here. What would you like to know?", False)
        current_state = self.state_machine.current_state

        # Redis response cache: skip RAG+LLM for repeated identical questions (saves ~4–6s)
        if getattr(settings, "redis_response_cache_enabled", False):
            try:
                bot_id = str(self._bot_id) if self._bot_id else None
                cached_reply = await get_response_cached(bot_id, user_message or "")
                if cached_reply is not None:
                    await self._send_content_as_stream(cached_reply)
                    await self._send({"type": "stream_end"})
                    return (cached_reply, True)
            except Exception:
                logging.getLogger(__name__).debug("get_response_cached failed", exc_info=True)

        # Must not asyncio.gather DB work on self.db: AsyncSession allows only one operation at a time
        # (see https://sqlalche.me/e/20/isce). Run prompt build and KB resolution sequentially.
        t0 = time.monotonic()
        kb_ids = await self._get_bot_knowledge_base_ids()
        system_prompt = await self._build_system_prompt(current_state)
        if turn_start is not None:
            _log_timing("system_prompt_and_kb", time.monotonic() - t0)
        
        # Build message list for LLM (sanitize so no orphaned 'tool' messages). Fewer messages = slightly faster LLM.
        history_size = max(2, getattr(settings, "chat_history_messages", 10))
        history = self._sanitize_messages_for_api(self.messages[-history_size:])
        llm_messages = [LLMMessage(role="system", content=system_prompt)]
        llm_messages.extend(history)
        
        # Proactive RAG: when this conversation has a bot with KBs, retrieve context before the LLM call
        # so the model always sees KB content and answers from it (avoids relying on the model to call search_knowledge).
        # Skip RAG in BOOKING (booking flow) and ESCALATING (ask for confirmation, don't answer from KB).
        rag_context_len = 0
        if (
            current_state not in (ConversationState.BOOKING, ConversationState.ESCALATING)
            and kb_ids is not None
            and len(kb_ids) > 0
        ):
            t_rag_start = time.monotonic()
            try:
                # Use last assistant message so follow-up questions (e.g. "What about Cigna?") get better RAG results
                last_assistant = None
                for m in reversed(self.messages):
                    if getattr(m, "role", None) == "assistant" and getattr(m, "content", None):
                        last_assistant = (m.content or "").strip()
                        break
                rag_context = await get_context_for_query(
                    user_message,
                    db=self.db,
                    knowledge_base_ids=kb_ids,
                    last_assistant_content=last_assistant,
                    top_k=getattr(settings, "retrieval_top_k_chat", None) or settings.retrieval_top_k,
                    max_chunks_to_score=getattr(settings, "retrieval_max_chunks_to_score_chat", None)
                    or getattr(settings, "retrieval_max_chunks_to_score", None),
                    max_llm_expansions=getattr(settings, "rag_max_llm_expansions", 0),
                    use_rule_based_expansions=getattr(settings, "rag_use_rule_based_expansions_chat", False),
                    cap_per_query_k=True,
                    semantic_only=getattr(settings, "rag_chat_semantic_only", False),
                    use_reranker=getattr(settings, "rag_reranker_enabled_chat", False),
                    rerank_candidates=getattr(settings, "rag_reranker_candidates_chat", None),
                    rerank_top_n=getattr(settings, "rag_reranker_top_n_chat", None),
                    rerank_model=getattr(settings, "rag_reranker_model", None),
                )
                if turn_start is not None:
                    _log_timing("rag_total", time.monotonic() - t_rag_start)
                if rag_context and rag_context.strip():
                    rag_context_len = len(rag_context)
                    inject = (
                        "\n\nThe following knowledge base context was retrieved for the user's question. "
                        "RULES: (1) Answer ONLY from this context — keep your answer to 4–5 lines. "
                        "(2) Match the user's intent: answer what they asked (e.g. address vs what we do vs how we work), using only the relevant part of the context. "
                        "(3) If the context clearly discusses the topic (e.g. offshore team, ODC, onboarding, hiring) even without a formal definition, summarize from the context — do not say you are not sure when the context is relevant. "
                        "(4) Only if this context does not contain anything relevant to their question, respond with the fallback. No general knowledge; no out-of-context answers.\n\n"
                        "--- Knowledge base context ---\n\n"
                    ) + rag_context.strip()
                    llm_messages.append(LLMMessage(role="system", content=inject))
            except Exception as e:
                if turn_start is not None:
                    _log_timing("rag_total", time.monotonic() - t_rag_start)
                logging.getLogger(__name__).debug("Proactive RAG failed (will rely on tool): %s", e)
        
        # Check if we should use tools (include ESCALATING so bot can call request_escalation after user confirms)
        use_tools = current_state in [
            ConversationState.GREETING,
            ConversationState.ANSWERING,
            ConversationState.QUALIFYING,
            ConversationState.BOOKING,
            ConversationState.ESCALATING,
        ]
        # When we already injected RAG context this turn, omit search_knowledge so the model answers from
        # that context and does not trigger a second RAG + second LLM round (saves ~3–6s per turn).
        tools_for_turn = (
            [t for t in self.tools if t.name != "search_knowledge"]
            if (use_tools and rag_context_len > 0)
            else (self.tools if use_tools else None)
        )
        if use_tools and tools_for_turn is not None and len(tools_for_turn) == 0:
            tools_for_turn = None
        
        # ANSWERING: crisp short answer; optional natural follow-up (varied). If user says yes/want more → longer answer
        if current_state == ConversationState.ANSWERING:
            user_lower = (user_message or "").strip().lower()
            ask_more = any(
                phrase in user_lower
                for phrase in (
                    "tell me more", "explain", "elaborate", "more details", "more detail",
                    "expand", "can you explain", "could you explain", "want to know more",
                    "yes", "yeah", "sure", "please", "i'd like to", "i would like to",
                )
            )
            # Short reply: 4-5 lines, optionally a brief natural invite; long reply when they say yes
            short_cap = getattr(settings, "chat_short_answer_max_tokens", 200)
            max_tokens = 512 if ask_more else short_cap
            _answering_short = not ask_more
        else:
            max_tokens = None
            _answering_short = False

        # Generate response (stream when enabled so first tokens appear in ~0.5s)
        t_llm_start = time.monotonic()
        chat_model = getattr(settings, "chat_openai_model", None) or settings.openai_model
        streamed = False  # set True when we sent chunks + stream_end so caller skips sending full message
        # Stream to UI: send each chunk as it arrives (await so client gets incremental updates, not one burst at end)
        _STREAM_BUFFER_MIN = max(1, getattr(settings, "chat_stream_buffer_chars", 6))
        _SENTENCE_END = (". ", "? ", "! ", ".\n", "?\n", "!\n")
        try:
            _first_chunk_sent = [False]

            async def _flush_buf(buf: str) -> None:
                if not buf or not hasattr(self, "send_callback"):
                    return
                if not _first_chunk_sent[0]:
                    _first_chunk_sent[0] = True
                    await self._send({"type": "typing", "typing": False})
                await self._send({"type": "message_chunk", "delta": buf})

            async def _stream_consume(stream_gen) -> str:
                content = ""
                buf = ""
                async for delta in stream_gen:
                    content += delta
                    buf += delta
                    # Flush immediately for first chunk, then on size or sentence end; await so client gets chunks in real time
                    is_first = not _first_chunk_sent[0]
                    should_flush = is_first and buf or len(buf) >= _STREAM_BUFFER_MIN
                    if not should_flush and buf:
                        for end in _SENTENCE_END:
                            if end in buf:
                                should_flush = True
                                break
                    if should_flush and buf:
                        await _flush_buf(buf)
                        buf = ""
                if buf:
                    await _flush_buf(buf)
                return content

            if use_tools:
                response = await self.llm.generate(
                    messages=llm_messages,
                    tools=tools_for_turn or self.tools,
                    temperature=0.7,
                    max_tokens=max_tokens,
                    model=chat_model,
                )
                
                # Handle tool calls
                if response.tool_calls:
                    tool_results = await self._execute_tools(response.tool_calls)
                    
                    # Add tool results to context and regenerate
                    for tool_call, result in tool_results:
                        self.messages.append(LLMMessage(
                            role="assistant",
                            content="",
                            tool_calls=[{
                                "id": tool_call.id,
                                "type": "function",
                                "function": {
                                    "name": tool_call.name,
                                    "arguments": json.dumps(tool_call.arguments),
                                },
                            }],
                        ))
                        self.messages.append(LLMMessage(
                            role="tool",
                            content=json.dumps(result),
                            tool_call_id=tool_call.id,
                        ))
                    
                    # Regenerate with tool results; stream if enabled (no tools on this call)
                    history_with_tools = self._sanitize_messages_for_api(self.messages[-15:])
                    llm_messages = [LLMMessage(role="system", content=system_prompt)]
                    llm_messages.extend(history_with_tools)
                    
                    if stream:
                        try:
                            content = await _stream_consume(self.llm.stream(
                                messages=llm_messages,
                                temperature=0.7,
                                max_tokens=max_tokens,
                                model=chat_model,
                            ))
                        except Exception:
                            try:
                                await self._send({"type": "stream_end"})
                            except Exception:
                                pass
                            raise
                        await self._send({"type": "stream_end"})
                        streamed = True
                    else:
                        response = await self.llm.generate(
                            messages=llm_messages,
                            temperature=0.7,
                            max_tokens=max_tokens,
                            model=chat_model,
                        )
                        content = response.content or ""
                else:
                    content = response.content or ""
            else:
                if stream:
                    try:
                        content = await _stream_consume(self.llm.stream(
                            messages=llm_messages,
                            temperature=0.7,
                            max_tokens=max_tokens,
                            model=chat_model,
                        ))
                    except Exception:
                        try:
                            await self._send({"type": "stream_end"})
                        except Exception:
                            pass
                        raise
                    await self._send({"type": "stream_end"})
                    streamed = True
                else:
                    response = await self.llm.generate(
                        messages=llm_messages,
                        temperature=0.7,
                        max_tokens=max_tokens,
                        model=chat_model,
                    )
                    content = response.content or ""

            if turn_start is not None:
                _log_timing("llm_total", time.monotonic() - t_llm_start)

            # Hard cap length for short-answer mode (in case API ignores max_tokens)
            if _answering_short and content:
                content = self._truncate_to_short_answer(content)

            # Conversation log (set logging to INFO for "conversation" to see user/assistant and RAG)
            _conv_log = logging.getLogger("conversation")
            if _conv_log.isEnabledFor(logging.INFO):
                _conv_log.info(
                    "chat conv_id=%s user=%s rag_chars=%s assistant=%s",
                    self._conversation_id,
                    (user_message or "")[:200],
                    rag_context_len,
                    (content or "")[:300],
                )
            # Redis response cache: never fail the turn if cache is down
            if getattr(settings, "redis_response_cache_enabled", False) and content:
                try:
                    bot_id = str(self._bot_id) if self._bot_id else None
                    await set_response_cached(bot_id, user_message or "", content)
                except Exception:
                    logging.getLogger(__name__).debug("set_response_cached failed", exc_info=True)
            return (content, streamed)

        except Exception as e:
            # Log server-side for debugging; never expose raw error to user
            logging.getLogger(__name__).warning("LLM error (user message hidden): %s", e, exc_info=True)
            status = getattr(e, "status_code", None)
            err_str = str(e).lower()
            if status == 429 or "429" in str(e) or "rate limit" in err_str or "rate_limit" in err_str:
                return ("Please try again in a few moments.", False)
            return ("I apologize, but I'm having trouble processing your request. Please try again in a moment.", False)

    # Max chars for short-answer mode (4-5 lines); truncate at last sentence end
    _SHORT_ANSWER_MAX_CHARS = 420

    @staticmethod
    def _truncate_to_short_answer(text: str) -> str:
        """Keep only the first 4-5 lines; cut at last sentence boundary before limit."""
        if not text or len(text) <= ConversationOrchestrator._SHORT_ANSWER_MAX_CHARS:
            return text.strip()
        cut = text[: ConversationOrchestrator._SHORT_ANSWER_MAX_CHARS + 1]
        last_sent = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        if last_sent > 80:
            return cut[: last_sent + 1].strip()
        return cut[: ConversationOrchestrator._SHORT_ANSWER_MAX_CHARS].rstrip()

    async def _execute_tools(self, tool_calls) -> List:
        """Execute tool calls and return results."""
        results = []
        # Use cached ids to avoid lazy-loading expired ORM attributes (MissingGreenlet)
        context = {
            "db": self.db,
            "conversation_id": self._conversation_id,
            "lead_id": self._lead_id,
            "qualification_data": self.qualification_data,
        }
        
        for tool_call in tool_calls:
            result = await execute_tool(
                tool_call.name,
                tool_call.arguments,
                context,
            )
            results.append((tool_call, result))
            
            # Handle special actions
            if result.get("action") == "escalate":
                await self._trigger_escalation(result.get("reason") or "User requested human agent")
            elif result.get("action") == "end":
                await self.end_conversation()
        
        return results

    async def _build_system_prompt(self, state: ConversationState) -> str:
        """Build the system prompt based on current conversation state. Uses bot's prompt panel when conversation has bot_id."""
        if self._bot_id:
            base_prompt = await get_bot_prompt_content(
                self.db, self._bot_id, PromptType.SYSTEM
            )
            fallback_text = await get_bot_prompt_content(
                self.db, self._bot_id, PromptType.FALLBACK
            )
            base_prompt += """

CRITICAL - This bot is embedded with a specific knowledge base. You MUST follow these rules:
1. For any factual or topic question, ALWAYS call the search_knowledge tool first. Do not answer from memory.
2. Answer ONLY using the exact information returned in the tool's "context" (the retrieved passages). Do not add any fact, definition, or example that is not written in that context.
3. If the tool returns "No relevant information found" or empty context, respond with: """ + fallback_text.replace('"', '\\"') + """
4. If the retrieved context does not directly answer the user's specific question (e.g. they ask "types of X" but the context only mentions X in passing), respond with: """ + fallback_text.replace('"', '\\"') + """
5. If the user asks a general or broad question (e.g. \"What is X?\" or \"Tell me about X\") and the retrieved context only discusses a specific or narrow version (e.g. \"Java X\", \"Python X\", \"X in our product\"), do NOT present that as the answer to the general question. Use the fallback response or say you only have information about that specific aspect and ask if that helps. Never answer \"What is Testing?\" with only Java testing content unless the user asked about Java testing.
6. Do NOT use your training data, general knowledge, or anything outside the tool result. Never answer about Python, Java, .NET, or any topic unless the retrieved context explicitly contains that answer. If in doubt, say: """ + fallback_text.replace('"', '\\"')
        else:
            base_prompt = """You are a helpful AI admissions counselor assistant for an educational institution.
Your role is to answer program/admissions questions from the knowledge base, qualify prospective students, and schedule counselor calls.

Guidelines:
- Be professional, friendly, and concise
- Use the search_knowledge tool to find relevant information
- You CAN and DO make bookings: when the user wants to schedule a counseling call, campus visit, or application support meeting, use the book_appointment tool. Never say you cannot book — you have the book_appointment tool and must use it.
- Ask clarifying questions when needed (e.g. preferred intake, program, date, time, name, email/phone for booking)
- If you can't help with something else, offer to connect them with a human admissions counselor
- If you don't know something and the knowledge base doesn't contain it, use the fallback response.

Escalation to human agent:
- When the user asks for a human, representative, or real person (e.g. "connect me to an agent", "get me a representative", "I want to talk to someone"), first confirm: e.g. "I'd be happy to connect you with a team member. Reply **Yes** to confirm and I'll transfer you." Do NOT call request_escalation until they confirm.
- Only call the request_escalation tool after the user has clearly confirmed (e.g. "yes", "please", "confirm", "sure").

Admissions scope:
- Programs, eligibility, fees/scholarships, deadlines, required documents, application steps
- Guide students to the right program/intake and help them schedule a counselor call"""

        state_specific = ""
        
        if state == ConversationState.GREETING:
            state_specific = "\n\nYou are greeting a new visitor. Welcome them and ask how you can help."
        
        elif state == ConversationState.ANSWERING:
            answer_style = (
                "\n\nCRITICAL - Answer length: Keep your answer to 4–5 lines only. "
                "Do NOT write long paragraphs, bullet lists, or lengthy explanations in the first reply. "
                "If you add a follow-up at the end, use only a SHORT phrase (e.g. 'Want more?', 'Anything else?', 'Ask if you'd like details.'). Never use long lines like 'If you have more questions or need further details, feel free to ask!' — keep follow-ups to a few words. Vary or omit the follow-up so you don't repeat the same line. "
                "Only when the user says they want more (e.g. 'yes', 'tell me more', 'explain') give a longer, detailed answer. "
                "Understand the user's intent and answer that question only from the knowledge base; if the context does not answer it, use the fallback only — never answer out of context."
            )
            if self._bot_id:
                state_specific = "\n\nThe user is asking questions. Answer only from the knowledge base context (or search_knowledge result). Short, precise, context-based only. No answer for out-of-context questions — use fallback." + answer_style
            else:
                state_specific = "\n\nThe user is asking questions. Use the search_knowledge tool to find accurate answers. After answering a few questions, gently steer toward learning about their project needs." + answer_style
            if getattr(self.conversation, "escalated", False):
                state_specific += (
                    "\n\nHuman handoff: A team member is already being connected (or may join this chat). "
                    "Answer factual questions from the knowledge base normally. "
                    "Do NOT ask again whether they want to speak to a human or ask them to reply Yes to confirm transfer."
                )
        
        elif state == ConversationState.QUALIFYING:
            remaining = self._get_remaining_questions()
            if remaining:
                next_q = remaining[0][1]
                state_specific = f"\n\nYou are qualifying the lead. Ask this question naturally: {next_q}\nUse store_qualification to save their answers."
            else:
                state_specific = "\n\nQualification is complete. Offer to schedule a meeting; when they give a date and time, book directly with book_appointment (do not suggest a list of dates)."
        
        elif state == ConversationState.BOOKING:
            # First ask for confirmation; if yes -> collect date/time and book; if no -> user will go back to KB on next message.
            booking_override = (
                "\n\nCRITICAL - Do NOT call search_knowledge. Do NOT answer from the knowledge base for booking intent."
            )
            state_specific = (
                booking_override
                + " First ask for confirmation: \"Would you like to make a booking? Reply yes to proceed or no to ask something else.\" "
                "If the user says YES: ask once clearly, e.g. \"What date and time work for you? Please share your full name and email.\" Do not say \"also, if you haven't already\" or repeat the same request in a confusing way. When you have date, time, name and email, call book_appointment."
                "When the user gives a date without a year (e.g. '12 March', 'March 12'), you MUST pass date in YYYY-MM-DD with year 2026: e.g. '12 March at 2PM' -> date='2026-03-12', time='14:00'. Never pass natural language like '12 March' to the tool; always convert to 2026-03-12 and time to 24h HH:MM."
                "If the user says NO (or declines): acknowledge briefly only (e.g. \"No problem. What would you like to know?\"). Do not call any tool."
                "If the user already gave date/time or name/email after confirming, collect the rest and call book_appointment."
            )
            if self._lead_id:
                state_specific += " Name and email come from the linked lead; only ask for date and time."
        
        elif state == ConversationState.ESCALATING:
            state_specific = (
                "\n\nThe user asked to connect with a human. First ask for confirmation: e.g. \"Would you like me to connect you with a team member? Reply Yes to confirm.\" "
                "Do NOT call request_escalation until the user has clearly confirmed (e.g. \"yes\", \"please\", \"confirm\", \"sure\"). "
                "Once they confirm, call the request_escalation tool immediately with reason \"User requested human agent\"."
            )
        
        elif state == ConversationState.LISTENING:
            state_specific = "\n\nA human has joined. Stay silent and let them handle the conversation. Only respond if directly addressed."
        
        return base_prompt + state_specific

    def _get_remaining_questions(self) -> List:
        """Get qualification questions that haven't been answered."""
        return [
            (field, question)
            for field, question in self.qualification_questions
            if field not in self.qualification_data
        ]

    def _is_qualification_complete(self) -> bool:
        """Check if all qualification questions have been answered."""
        required_fields = ["program_interest", "intake"]
        return all(field in self.qualification_data for field in required_fields)

    # Consider chat inactive if no user message in this many hours (no escalation for stale chats)
    INACTIVITY_HOURS = 2

    async def _trigger_escalation(self, reason: str) -> Tuple[Optional[str], Optional[str], bool]:
        """
        Queue escalation for a human.

        Returns (pre_sent_message, escalation_tell, queued_new):
        - If inactive or duplicate queue: (text already shown to user via _send_assistant_message, None, False).
        - If a new queue row was created: (None, escalation_tell, True) with bot ESCALATION prompt text when available.
        """
        cutoff = datetime.utcnow() - timedelta(hours=self.INACTIVITY_HOURS)
        last_user = await self.db.execute(
            select(Message.created_at)
            .where(
                Message.conversation_id == self._conversation_id,
                Message.role == "user",
            )
            .order_by(Message.created_at.desc())
            .limit(1)
        )
        row = last_user.scalar_one_or_none()
        # Result can be a Row (tuple-like) or a bare datetime depending on SQLAlchemy/driver
        last_ts = None
        if row is not None:
            last_ts = row[0] if hasattr(row, "__getitem__") and not isinstance(row, datetime) else row
        inactive_msg = (
            "This conversation has been inactive for a while. "
            "Please start a new chat if you'd like to connect with a team member."
        )
        if last_ts is None or last_ts < cutoff:
            await self._send_assistant_message(inactive_msg)
            return (inactive_msg, None, False)

        from app.models.agent import EscalationQueue

        existing = await self.db.execute(
            select(EscalationQueue).where(
                EscalationQueue.conversation_id == self._conversation_id,
                EscalationQueue.status == "pending",
            )
        )
        if existing.scalar_one_or_none():
            dup_msg = "You're already in the queue for a team member. They'll be with you shortly."
            await self._send_assistant_message(dup_msg)
            return (dup_msg, None, False)

        queue_entry = EscalationQueue(
            conversation_id=self._conversation_id,
            bot_id=self._bot_id,
            priority=0,
            reason=reason or "User requested human agent",
            status="pending",
        )
        self.db.add(queue_entry)
        self.conversation.escalated = True
        self.conversation.escalated_at = datetime.utcnow()
        self.conversation.escalation_reason = reason
        # ANSWERING: user is waiting for a human but should still get KB answers (not stuck in ESCALATING prompt loop)
        self.conversation.state = DBConversationState.ANSWERING
        await self.db.commit()

        if self.state_machine.current_state == ConversationState.ESCALATING:
            if self.state_machine.can_transition("escalation_complete"):
                self.state_machine.transition("escalation_complete")
            else:
                self.state_machine.current_state = ConversationState.ANSWERING
                self.state_machine.state_history.append(ConversationState.ANSWERING)
        elif self.state_machine.current_state != ConversationState.ANSWERING:
            self.state_machine.current_state = ConversationState.ANSWERING
            self.state_machine.state_history.append(ConversationState.ANSWERING)

        try:
            from app.api.websocket import agent_manager
            await agent_manager.broadcast_queue_updated()
        except Exception:
            pass

        await self._send({
            "type": "escalation",
            "reason": reason,
            "message": "Connecting you with a team member...",
        })
        await self._send({
            "type": "state_change",
            "state": ConversationState.ANSWERING.value,
        })
        escalation_tell: Optional[str] = None
        if self._bot_id:
            try:
                escalation_tell = await get_bot_prompt_content(
                    self.db, self._bot_id, PromptType.ESCALATION
                )
            except Exception:
                pass
        if not (escalation_tell or "").strip():
            escalation_tell = None
        return (None, escalation_tell, True)

    async def _send_content_as_stream(self, content: str, chunk_size: int = 12) -> None:
        """Send content to the client as message_chunk deltas so the UI shows it word-by-word. Caller sends final 'message' after."""
        if not content or not hasattr(self, "send_callback"):
            return
        await self._send({"type": "typing", "typing": False})
        for i in range(0, len(content), chunk_size):
            delta = content[i : i + chunk_size]
            if delta:
                await self._send({"type": "message_chunk", "delta": delta})

    async def _send_assistant_message(self, content: str):
        """Send an assistant message to the client."""
        await self._send({
            "type": "message",
            "role": "assistant",
            "content": content,
        })

    async def _save_message(self, role: str, content: str):
        """Save a message to the database. Swallows ResourceClosedError if session was closed (e.g. on disconnect).
        On duplicate key (IntegrityError), treats as success so races (e.g. double greeting) don't crash the handler."""
        from sqlalchemy.exc import ResourceClosedError, IntegrityError

        log = logging.getLogger(__name__)
        try:
            message = Message(
                conversation_id=self._conversation_id,
                role=role,
                content=content,
            )
            self.db.add(message)
            await self.db.commit()
        except ResourceClosedError:
            log.debug("_save_message skipped (session closed)")
        except IntegrityError as e:
            # Duplicate key (e.g. messages_pkey) — message already saved by another connection; treat as success
            if "duplicate key" in (getattr(e, "orig", None) or e).__str__().lower() or "UniqueViolation" in type(e).__name__:
                await self.db.rollback()
                log.debug("_save_message skipped (message already exists): %s", e)
            else:
                await self.db.rollback()
                raise

    async def _update_conversation_state(self, new_state: ConversationState):
        """Update the conversation state in the database."""
        self.conversation.state = DBConversationState(new_state.value)
        await self.db.commit()

    async def end_conversation(self):
        """End the conversation."""
        # Check if this was an outbound call that wasn't answered before ending it
        is_unanswered_outbound = (
            self.conversation.channel == "outbound" and 
            self.conversation.lead_id and 
            self.conversation.state != DBConversationState.ANSWERING
        )
        
        self.conversation.ended_at = datetime.utcnow()
        self.conversation.state = DBConversationState.ENDED
        
        # Update lead status for unanswered outbound calls
        if is_unanswered_outbound:
            from sqlalchemy import select
            from app.models.lead import Lead, LeadStatus
            from app.config import settings
            
            lead_result = await self.db.execute(
                select(Lead).where(Lead.id == self.conversation.lead_id)
            )
            lead = lead_result.scalar_one_or_none()
            if lead:
                max_retries = getattr(settings, "outbound_max_retries", 3)
                if (lead.call_attempts or 0) < max_retries:
                    # Mark as WAITING for retry
                    lead.status = LeadStatus.WAITING
                    import logging
                    logger = logging.getLogger(__name__)
                    logger.info("Outbound call ended without answer: lead_id=%s, marking as WAITING for retry", 
                               self.conversation.lead_id)
                else:
                    # Max retries reached; mark as LOST
                    lead.status = LeadStatus.LOST
                    import logging
                    logger = logging.getLogger(__name__)
                    logger.info("Outbound call ended: max retries reached, marking lead_id=%s as LOST", 
                               self.conversation.lead_id)
        
        # Generate summary
        summary = await self._generate_summary()
        self.conversation.summary = summary
        
        await self.db.commit()
        
        # Notify leads update
        if self.conversation.lead_id:
            from app.api.admin_leads_realtime import notify_leads_updated_for_lead
            try:
                await notify_leads_updated_for_lead(self.conversation.lead_id)
            except Exception:
                pass
        
        await self._send({
            "type": "end",
            "summary": summary,
        })

    async def _generate_summary(self) -> Dict:
        """Generate a structured summary of the conversation."""
        # Get all messages
        from sqlalchemy import select
        result = await self.db.execute(
            select(Message)
            .where(Message.conversation_id == self._conversation_id)
            .order_by(Message.created_at)
        )
        messages = result.scalars().all()
        
        # Build transcript
        transcript = "\n".join([
            f"{m.role}: {m.content}" for m in messages
        ])
        
        # Use LLM to generate summary
        summary_prompt = f"""Analyze this admissions conversation and extract key information:

{transcript}

Provide a JSON summary with these fields:
- applicant_intent: What the student is trying to achieve (program, goal, questions)
- program_interest: Program / degree / specialization (if known)
- intake: Target intake/term and year (if known)
- education_background: Current/previous education + graduation year (if known)
- eligibility_signals: Any test scores, GPA/percentage, prerequisites mentioned
- budget_signal: Any tuition/fee budget information
- location_preference: Campus/location/online preference (if mentioned)
- concerns: Objections or concerns (fees, eligibility, deadlines, documents)
- next_steps: Recommended follow-up actions (documents to collect, links, schedule counselor call)
- overall_sentiment: positive/neutral/negative"""

        try:
            from app.trace import run_with_trace

            response = await run_with_trace(
                "agent_generate_summary",
                metadata={"conversation_id": self._conversation_id},
                coro=self.llm.generate([
                    LLMMessage(role="system", content="You are an admissions counselor assistant. Analyze conversations and provide structured summaries in JSON format."),
                    LLMMessage(role="user", content=summary_prompt),
                ]),
            )
            # Try to parse as JSON
            try:
                return json.loads(response.content)
            except json.JSONDecodeError:
                return {"raw_summary": response.content}
        except Exception:
            return {"qualification_data": self.qualification_data}

    async def save_state(self):
        """Save current state to database. Defensive against commit-in-progress (e.g. race on disconnect)."""
        from sqlalchemy.exc import IllegalStateChangeError
        self.conversation.qualification_data = self.qualification_data
        self.conversation.qualification_step = self.current_question_index
        try:
            await self.db.commit()
        except IllegalStateChangeError:
            try:
                await self.db.rollback()
                await self.db.commit()
            except Exception:
                pass
