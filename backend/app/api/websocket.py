"""WebSocket handler for real-time chat."""

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timedelta
from typing import Dict, Optional, Set, List

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError, ResourceClosedError, OperationalError, InterfaceError as SQLInterfaceError
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db.database import AsyncSessionLocal
from app.models.conversation import Conversation, Message, ConversationChannel, ConversationState
from app.models.bot import Bot
from app.core.orchestrator import ConversationOrchestrator
from app.config import settings

router = APIRouter()

# Serialize get_or_create_conversation per session_id to avoid duplicate-key race when
# multiple connections (e.g. chat + reconnect) use the same session at once.
_conversation_locks: Dict[str, asyncio.Lock] = {}
_conversation_locks_lock = asyncio.Lock()

# Serialize "count messages + send greeting" per conversation so only one connection sends the greeting.
_greeting_locks: Dict[str, asyncio.Lock] = {}
_greeting_locks_lock = asyncio.Lock()


class CrawlProgressManager:
    """Manage WebSocket connections for crawl progress updates."""
    
    def __init__(self):
        self.connections: Dict[str, Set[WebSocket]] = {}  # source_id -> set of websockets
    
    async def connect(self, websocket: WebSocket, source_id: str):
        """Accept and store a new connection."""
        await websocket.accept()
        if source_id not in self.connections:
            self.connections[source_id] = set()
        self.connections[source_id].add(websocket)
    
    def disconnect(self, websocket: WebSocket, source_id: str):
        """Remove a connection."""
        if source_id in self.connections:
            self.connections[source_id].discard(websocket)
            if not self.connections[source_id]:
                del self.connections[source_id]
    
    async def broadcast_progress(self, source_id: str, progress: dict):
        """Broadcast progress to all connected clients for a source."""
        if source_id in self.connections:
            disconnected = set()
            for websocket in self.connections[source_id]:
                try:
                    await websocket.send_json(progress)
                except Exception:
                    disconnected.add(websocket)
            
            # Clean up disconnected
            for ws in disconnected:
                self.connections[source_id].discard(ws)


crawl_progress_manager = CrawlProgressManager()


class AgentConnectionManager:
    """Manage WebSocket connections for human agents."""
    
    def __init__(self):
        self.connections: Dict[str, WebSocket] = {}  # agent_id -> websocket
        self.agent_conversations: Dict[str, Set[str]] = {}  # agent_id -> set of conversation_ids
        self.conversation_sessions: Dict[str, str] = {}  # conversation_id -> user session_id (to relay messages)
    
    async def connect(self, websocket: WebSocket, agent_id: str):
        """Accept and store agent connection."""
        await websocket.accept()
        self.connections[agent_id] = websocket
        if agent_id not in self.agent_conversations:
            self.agent_conversations[agent_id] = set()
    
    def disconnect(self, agent_id: str, websocket: WebSocket = None):
        """Remove agent connection."""
        if agent_id in self.connections:
            if websocket is None or self.connections[agent_id] is websocket:
                del self.connections[agent_id]
    
    async def send_to_agent(self, agent_id: str, message: dict):
        """Send message to a specific agent."""
        if agent_id in self.connections:
            try:
                await self.connections[agent_id].send_json(message)
            except Exception:
                self.disconnect(agent_id)
    
    async def broadcast_to_agents(self, agent_ids: List[str], message: dict):
        """Broadcast message to multiple agents."""
        for agent_id in agent_ids:
            await self.send_to_agent(agent_id, message)

    async def broadcast_conversation_taken(self, conversation_id: str, by_agent_id: str):
        """Notify all connected agents except the one who took control that a conversation was taken (so they remove it from queue)."""
        for agent_id in list(self.connections.keys()):
            if agent_id != by_agent_id:
                await self.send_to_agent(agent_id, {
                    "type": "conversation_taken",
                    "conversation_id": conversation_id,
                })

    async def broadcast_queue_updated(self):
        """Push per-agent queue + active counts to all connected agents (no HTTP polling needed)."""
        from app.db.database import AsyncSessionLocal
        from app.api.routes.agent_dashboard import get_agent_portal_counts

        async with AsyncSessionLocal() as db:
            for agent_id in list(self.connections.keys()):
                qc, ac = await get_agent_portal_counts(db, agent_id)
                await self.send_to_agent(agent_id, {
                    "type": "queue_updated",
                    "count": qc,
                    "active_count": ac,
                    "timestamp": datetime.utcnow().isoformat(),
                })
    
    async def notify_escalation(self, agent_ids: List[str], conversation_id: str, reason: str = None):
        """Notify agents about a new escalation."""
        await self.broadcast_to_agents(agent_ids, {
            "type": "escalation",
            "conversation_id": conversation_id,
            "reason": reason,
            "timestamp": datetime.utcnow().isoformat(),
        })
    
    async def notify_user_message(self, agent_id: str, conversation_id: str, message: dict):
        """Notify agent about a new user message in their conversation."""
        await self.send_to_agent(agent_id, {
            "type": "user_message",
            "conversation_id": conversation_id,
            "message": message,
        })
    
    async def send_whisper(self, to_agent_id: str, from_agent_name: str, conversation_id: str, content: str):
        """Send a whisper message to an agent (from supervisor)."""
        await self.send_to_agent(to_agent_id, {
            "type": "whisper",
            "conversation_id": conversation_id,
            "from_agent_name": from_agent_name,
            "content": content,
            "timestamp": datetime.utcnow().isoformat(),
        })
    
    async def notify_transfer_request(self, to_agent_id: str, transfer_id: str, from_agent_name: str, conversation_id: str):
        """Notify agent about a transfer request."""
        await self.send_to_agent(to_agent_id, {
            "type": "transfer_request",
            "transfer_id": transfer_id,
            "from_agent_name": from_agent_name,
            "conversation_id": conversation_id,
            "timestamp": datetime.utcnow().isoformat(),
        })

    async def broadcast_transfer_accepted(self, transfer_id: str, conversation_id: str, accepted_by_agent_id: str):
        """Notify all connected agents except the one who accepted that a transfer was accepted (so they remove it from queue)."""
        for agent_id in list(self.connections.keys()):
            if agent_id != accepted_by_agent_id:
                await self.send_to_agent(agent_id, {
                    "type": "transfer_accepted",
                    "transfer_id": transfer_id,
                    "conversation_id": conversation_id,
                })
    
    async def notify_sla_warning(self, agent_id: str, conversation_id: str, sla_type: str, seconds_remaining: int):
        """Notify agent about an SLA warning."""
        await self.send_to_agent(agent_id, {
            "type": "sla_warning",
            "conversation_id": conversation_id,
            "sla_type": sla_type,
            "seconds_remaining": seconds_remaining,
            "timestamp": datetime.utcnow().isoformat(),
        })
    
    def track_conversation(self, agent_id: str, conversation_id: str, user_session_id: str = None):
        """Track that an agent is handling a conversation."""
        if agent_id not in self.agent_conversations:
            self.agent_conversations[agent_id] = set()
        self.agent_conversations[agent_id].add(conversation_id)
        if user_session_id:
            self.conversation_sessions[conversation_id] = user_session_id
    
    def untrack_conversation(self, agent_id: str, conversation_id: str):
        """Stop tracking a conversation for an agent."""
        if agent_id in self.agent_conversations:
            self.agent_conversations[agent_id].discard(conversation_id)
        if conversation_id in self.conversation_sessions:
            del self.conversation_sessions[conversation_id]
    
    def get_user_session(self, conversation_id: str) -> Optional[str]:
        """Get the user's session ID for a conversation."""
        return self.conversation_sessions.get(conversation_id)


agent_manager = AgentConnectionManager()


class ConnectionManager:
    """Manage WebSocket connections."""

    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.orchestrators: Dict[str, ConversationOrchestrator] = {}
        self.connection_times: Dict[str, float] = {}  # session_id -> time.monotonic() when connection opened

    async def connect(self, websocket: WebSocket, session_id: str):
        """Accept and store a new connection."""
        await websocket.accept()
        self.active_connections[session_id] = websocket
        self.connection_times[session_id] = time.monotonic()

    def disconnect(self, session_id: str):
        """Remove a connection."""
        if session_id in self.active_connections:
            del self.active_connections[session_id]
        self.connection_times.pop(session_id, None)
        if session_id in self.orchestrators:
            del self.orchestrators[session_id]

    def get_connection_time(self, session_id: str) -> Optional[float]:
        """Return time.monotonic() when this session's connection was opened, or None."""
        return self.connection_times.get(session_id)

    async def send_message(self, session_id: str, message: dict):
        """Send a message to a specific session."""
        if session_id in self.active_connections:
            try:
                await self.active_connections[session_id].send_json(message)
            except (WebSocketDisconnect, RuntimeError, Exception):
                # Client disconnected; silently ignore
                pass

    def get_orchestrator(self, session_id: str) -> Optional[ConversationOrchestrator]:
        """Get the orchestrator for a session."""
        return self.orchestrators.get(session_id)

    def set_orchestrator(self, session_id: str, orchestrator: ConversationOrchestrator):
        """Set the orchestrator for a session."""
        self.orchestrators[session_id] = orchestrator


manager = ConnectionManager()


async def _process_message_with_timeout(
    session_id: str,
    orchestrator: ConversationOrchestrator,
    content: str,
    metadata: dict,
) -> None:
    """Run process_user_message with a timeout so we always respond under load (no silent hang)."""
    from app.langfuse_ref import run_with_trace

    trace_metadata = {
        "conversation_id": str(orchestrator.conversation.id),
        "bot_id": str(orchestrator.conversation.bot_id) if orchestrator.conversation.bot_id else None,
        "source": metadata.get("source", "chat"),
        "model": settings.openai_model,
    }
    timeout = getattr(settings, "chat_response_timeout_seconds", 90.0)
    connection_open_time = manager.get_connection_time(session_id)
    try:
        await asyncio.wait_for(
            run_with_trace(
                "agent_turn",
                metadata=trace_metadata,
                coro=orchestrator.process_user_message(
                    content, metadata, user_message_already_saved=True,
                    connection_open_time=connection_open_time,
                    stream=getattr(settings, "chat_stream_response", True),
                ),
            ),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        log = logging.getLogger(__name__)
        log.warning(
            "Chat response timeout after %.0fs session_id=%s",
            timeout,
            session_id,
        )
        try:
            await manager.send_message(session_id, {"type": "typing", "typing": False})
            await manager.send_message(session_id, {
                "type": "error",
                "content": "The request is taking longer than usual. Please try again in a moment.",
            })
        except Exception:
            pass


@router.websocket("/chat/{session_id}")
async def websocket_chat(
    websocket: WebSocket,
    session_id: str,
    bot_id: Optional[str] = Query(None, description="Bot ID for embed; chat uses this bot's knowledge base"),
):
    """
    WebSocket endpoint for real-time chat.
    
    When bot_id is provided (e.g. from embed), the conversation and RAG are scoped to that bot.
    
    Message format (incoming):
    {
        "type": "message",
        "content": "user message text",
        "metadata": {...}  // optional
    }
    
    Message format (outgoing):
    {
        "type": "message" | "typing" | "sources" | "error" | "state_change",
        "content": "...",
        "sources": [...],  // for RAG responses
        "state": "...",    // for state changes
    }
    """
    await manager.connect(websocket, session_id)

    from sqlalchemy.exc import IllegalStateChangeError
    from sqlalchemy import select, func
    try:
        async with AsyncSessionLocal() as db:
            try:
                # When embed provides bot_id, validate the bot exists to avoid IntegrityError and show a clear error
                if bot_id:
                    bot_result = await db.execute(select(Bot.id).where(Bot.id == bot_id))
                    if bot_result.scalar_one_or_none() is None:
                        await manager.send_message(session_id, {
                            "type": "error",
                            "content": "Bot not found. Please check the embed link.",
                        })
                        return
                # Create or get conversation (optionally scoped to bot for embed)
                conversation = await get_or_create_conversation(session_id, db, bot_id=bot_id)
                conversation_id = str(conversation.id)

                # If chat is stale (no user message in chat_stale_hours or tab was closed and user reconnected), reset context
                chat_stale_hours = settings.chat_stale_hours
                cutoff = datetime.utcnow() - timedelta(hours=chat_stale_hours)
                last_user_result = await db.execute(
                    select(Message.created_at)
                    .where(
                        Message.conversation_id == conversation_id,
                        Message.role == "user",
                    )
                    .order_by(Message.created_at.desc())
                    .limit(1)
                )
                last_user_row = last_user_result.first()
                last_user_at = last_user_row[0] if last_user_row is not None else None
                session_reset = last_user_at is None or last_user_at < cutoff
                if session_reset:
                    conversation.state = ConversationState.GREETING
                    conversation.qualification_data = {}
                    conversation.qualification_step = 0
                    await db.commit()
                    await db.refresh(conversation)

                # Create orchestrator. Send to this handler's websocket so the connection that opened
                # always receives greeting and responses (avoids race where a second connection overwrites
                # manager and the first never gets the greeting). Callback must be async (WebSocket.send_json is async).
                async def send_to_ws(msg: dict):
                    try:
                        await websocket.send_json(msg)
                    except (WebSocketDisconnect, RuntimeError) as _ignore:
                        # Client disconnected; silently ignore (normal behavior)
                        pass
                orchestrator = ConversationOrchestrator(
                    conversation=conversation,
                    db=db,
                    send_callback=send_to_ws,
                )
                manager.set_orchestrator(session_id, orchestrator)

                # Send greeting only if this conversation has no messages yet (avoids duplicate on reconnect).
                # Serialize per conversation so two connections for the same session don't both send greeting.
                async with _greeting_locks_lock:
                    if conversation_id not in _greeting_locks:
                        _greeting_locks[conversation_id] = asyncio.Lock()
                    greeting_lock = _greeting_locks[conversation_id]
                async with greeting_lock:
                    msg_count_result = await db.execute(
                        select(func.count(Message.id)).where(Message.conversation_id == conversation_id)
                    )
                    msg_count = (msg_count_result.scalar() or 0)
                    if msg_count == 0:
                        # Resolve KB IDs in parallel with greeting so first user message doesn't pay kb_resolve latency
                        async def preload_kb_ids():
                            if not conversation.bot_id:
                                orchestrator.set_cached_knowledge_base_ids(None)
                                return
                            try:
                                async with AsyncSessionLocal() as db2:
                                    bot_result = await db2.execute(
                                        select(Bot)
                                        .options(selectinload(Bot.knowledge_bases))
                                        .where(Bot.id == conversation.bot_id)
                                    )
                                    bot = bot_result.scalar_one_or_none()
                                    if not bot or not getattr(bot, "knowledge_bases", None):
                                        orchestrator.set_cached_knowledge_base_ids([])
                                    else:
                                        orchestrator.set_cached_knowledge_base_ids([str(kb.id) for kb in bot.knowledge_bases])
                            except Exception:
                                pass  # first turn will resolve via _get_bot_knowledge_base_ids as before
                        # Send greeting with timeout (5 sec) and preload KB IDs in parallel
                        try:
                            await asyncio.wait_for(
                                asyncio.gather(orchestrator.send_greeting(), preload_kb_ids()),
                                timeout=5.0
                            )
                        except asyncio.TimeoutError:
                            # Greeting took too long; log but continue (client can still chat)
                            logging.getLogger(__name__).warning(
                                "Greeting timeout for session_id=%s", session_id
                            )
                        except (WebSocketDisconnect, RuntimeError):
                            # Client disconnected before greeting sent; safe to ignore
                            pass
                        except Exception as e:
                            # Log unexpected errors but don't crash
                            logging.getLogger(__name__).warning(
                                "Greeting error for session_id=%s: %s", session_id, type(e).__name__
                            )
                    else:
                        # Reconnect: send history so client can restore chat, or empty if session was reset (stale/tab closed)
                        if session_reset:
                            await manager.send_message(session_id, {
                                "type": "history",
                                "messages": [],
                                "session_reset": True,
                            })
                        else:
                            history_result = await db.execute(
                                select(Message)
                                .where(Message.conversation_id == conversation_id)
                                .order_by(Message.created_at.asc())
                            )
                            history_messages = history_result.scalars().all()
                            await manager.send_message(session_id, {
                                "type": "history",
                                "messages": [m.to_dict() for m in history_messages],
                            })

                # Track this session for agent relay
                agent_manager.conversation_sessions[conversation_id] = session_id

                # Message loop
                while True:
                    data = await websocket.receive_text()
                    message = json.loads(data)

                    if message.get("type") == "message":
                        content = message.get("content", "")
                        metadata = message.get("metadata", {})

                        # Re-query conversation and refresh from DB so we see latest control_mode
                        # (e.g. agent took control in another request; avoid AI answering when human has control)
                        conv_result = await db.execute(
                            select(Conversation).where(Conversation.id == conversation_id).execution_options(populate_existing=True)
                        )
                        conv = conv_result.scalar_one_or_none()
                        if conv is not None:
                            conversation = conv
                            await db.refresh(conversation)
                        print(f"DEBUG control_mode={conversation.control_mode} assigned_agent={conversation.assigned_agent_id}")

                        # Save user message first
                        user_msg = Message(
                            conversation_id=conversation_id,
                            role="user",
                            content=content,
                        )
                        db.add(user_msg)
                        await db.commit()
                        await db.refresh(user_msg)

                        # Conversation log: user message (when agent is assigned, so agent-user chat)
                        if conversation.assigned_agent_id:
                            _conv_log = logging.getLogger("conversation")
                            if _conv_log.isEnabledFor(logging.INFO):
                                _conv_log.info(
                                    "user_message conv_id=%s assigned_agent_id=%s content=%s",
                                    conversation_id,
                                    conversation.assigned_agent_id,
                                    (content or "")[:300],
                                )

                        # Route based on control mode
                        if conversation.control_mode == "human":
                            # Route to human agent
                            if conversation.assigned_agent_id:
                                print(f"DEBUG: Sending user_message to agent={conversation.assigned_agent_id} conv={str(conversation.id)} agent_connected={conversation.assigned_agent_id in agent_manager.connections}")
                                await agent_manager.notify_user_message(
                                    conversation.assigned_agent_id,
                                    str(conversation.id),
                                    user_msg.to_dict()
                                )
                            # Don't process with AI when human is in control
                        elif conversation.control_mode == "hybrid":
                            # Notify agent AND process with AI
                            if conversation.assigned_agent_id:
                                await agent_manager.notify_user_message(
                                    conversation.assigned_agent_id,
                                    str(conversation.id),
                                    user_msg.to_dict()
                                )
                            await _process_message_with_timeout(
                                session_id, orchestrator, content, metadata
                            )
                        else:
                            # AI control mode - process normally (user message already saved above)
                            await _process_message_with_timeout(
                                session_id, orchestrator, content, metadata
                            )

                    elif message.get("type") == "typing":
                        # User is typing - could be used for analytics
                        pass

                    elif message.get("type") == "end":
                        # End conversation
                        try:
                            await orchestrator.end_conversation()
                        except (WebSocketDisconnect, RuntimeError):
                            # Client already disconnected; safe to ignore
                            pass
                        break

            except WebSocketDisconnect:
                # Save conversation state (don't let save_state crash the handler)
                try:
                    if manager.get_orchestrator(session_id):
                        await manager.get_orchestrator(session_id).save_state()
                except Exception:
                    logging.getLogger(__name__).debug(
                        "Save state on disconnect failed (session may already be closing): %s", session_id
                    )
            except Exception as e:
                # ClientDisconnected is normal when user closes tab/refreshes - log as debug only
                from uvicorn.protocols.utils import ClientDisconnected as UV_ClientDisconnected
                if isinstance(e, (WebSocketDisconnect, UV_ClientDisconnected)):
                    logging.getLogger(__name__).debug(
                        "WebSocket disconnected (normal): session_id=%s", session_id
                    )
                    return
                
                # Log full error server-side; never send SQL/query details or stack traces to the client
                log = logging.getLogger(__name__)
                log.exception(
                    "WebSocket chat error session_id=%s bot_id=%s: %s",
                    session_id,
                    bot_id,
                    type(e).__name__,
                )
                # User-friendly messages for known failure types
                if isinstance(e, IntegrityError):
                    safe_message = "A conflict occurred. Please refresh the chat and try again."
                elif isinstance(e, (ResourceClosedError, OperationalError)):
                    safe_message = "Connection was reset. Please refresh the chat."
                elif isinstance(e, SQLInterfaceError) or "prepared" in (getattr(e, "message", None) or str(e)).lower() or "transaction" in (getattr(e, "message", None) or str(e)).lower():
                    safe_message = "Connection was reset. Please refresh the chat."
                else:
                    err_text = (getattr(e, "message", None) or str(e)).strip()
                    if (
                        err_text
                        and len(err_text) < 200
                        and "SELECT " not in err_text
                        and "FROM " not in err_text
                        and "conversations" not in err_text.lower()
                        and "Traceback" not in err_text
                        and "prepared" not in err_text.lower()
                    ):
                        safe_message = err_text
                    else:
                        safe_message = "Something went wrong. Please try again or refresh the chat."
                try:
                    await manager.send_message(session_id, {
                        "type": "error",
                        "content": safe_message,
                    })
                except Exception:
                    log.exception("Failed to send error message to client")
            finally:
                # Unregister from agent relay and mark conversation ended when user disconnects.
                # Always rollback if we leave via exception so the connection is never returned
                # to the pool with an open transaction (avoids "cannot use Connection.transaction()
                # in a manually started transaction" on subsequent requests).
                try:
                    conv_result = await db.execute(
                        select(Conversation).where(Conversation.session_id == session_id)
                    )
                    conv = conv_result.scalar_one_or_none()
                    if conv:
                        # Only remove session tracking if NOT under human control
                        if conv.control_mode != "human":
                            agent_manager.conversation_sessions.pop(str(conv.id), None)
                        # Mark chat as ended and set duration so chat logs show "Ended" and duration
                        if not conv.ended_at:
                            conv.state = ConversationState.ENDED
                            conv.ended_at = datetime.utcnow()
                            if conv.started_at:
                                delta = conv.ended_at - conv.started_at
                                conv.call_duration = int(delta.total_seconds())
                            await db.commit()
                except Exception:
                    pass
                finally:
                    try:
                        await db.rollback()
                    except Exception:
                        pass
    except IllegalStateChangeError:
        # Session close() raced with commit() during disconnect/reload; safe to ignore
        logging.getLogger(__name__).debug(
            "Chat session cleanup skipped (commit in progress): session_id=%s", session_id
        )
    finally:
        manager.disconnect(session_id)


async def get_or_create_conversation(
    session_id: str,
    db: AsyncSession,
    bot_id: Optional[str] = None,
) -> Conversation:
    """Get existing conversation or create a new one. Optionally scope to bot_id (for embed).
    Serialized per session_id so multiple connections (e.g. chat + reconnect) don't race and
    hit duplicate key; IntegrityError is still handled as a fallback.
    """
    from sqlalchemy import select

    async with _conversation_locks_lock:
        if session_id not in _conversation_locks:
            _conversation_locks[session_id] = asyncio.Lock()
        lock = _conversation_locks[session_id]
    async with lock:
        result = await db.execute(
            select(Conversation).where(Conversation.session_id == session_id)
        )
        conversation = result.scalar_one_or_none()

        if not conversation:
            admin_id = None
            if bot_id:
                bot_result = await db.execute(select(Bot).where(Bot.id == bot_id))
                bot = bot_result.scalar_one_or_none()
                if bot:
                    admin_id = bot.admin_id
            conversation = Conversation(
                session_id=session_id,
                channel=ConversationChannel.CHAT,
                state=ConversationState.GREETING,
                bot_id=bot_id,
                admin_id=admin_id,
            )
            db.add(conversation)
            try:
                await db.commit()
                await db.refresh(conversation)
            except IntegrityError:
                # Fallback if another process created this session_id.
                await db.rollback()
                result = await db.execute(
                    select(Conversation).where(Conversation.session_id == session_id)
                )
                conversation = result.scalar_one_or_none()
                if not conversation:
                    raise
                if bot_id and (not conversation.bot_id or conversation.bot_id != bot_id):
                    conversation.bot_id = bot_id
                    bot_result = await db.execute(select(Bot).where(Bot.id == bot_id))
                    b = bot_result.scalar_one_or_none()
                    if b:
                        conversation.admin_id = b.admin_id
                    await db.commit()
                    await db.refresh(conversation)
        elif bot_id and (not conversation.bot_id or conversation.bot_id != bot_id):
            # Use the bot from the current embed URL so the right KB is used (e.g. switch from Tom to Python embed)
            conversation.bot_id = bot_id
            bot_result = await db.execute(select(Bot).where(Bot.id == bot_id))
            b = bot_result.scalar_one_or_none()
            if b:
                conversation.admin_id = b.admin_id
            await db.commit()
            await db.refresh(conversation)

        return conversation


@router.websocket("/twilio-stream/{conversation_id}")
async def websocket_twilio_stream(websocket: WebSocket, conversation_id: str):
    """
    WebSocket endpoint for Twilio Media Streams.

    This receives real-time audio from Twilio calls and sends audio back.
    Used for AI voice calls via phone.
    """
    from app.voice.twilio_stream import handle_twilio_stream
    await handle_twilio_stream(websocket, conversation_id)


@router.websocket("/conversation-relay/{conversation_id}")
async def websocket_conversation_relay(websocket: WebSocket, conversation_id: str):
    """
    WebSocket endpoint for Twilio Conversation Relay.

    Twilio handles STT (Google) and TTS (Google) on their edge.
    We receive text transcripts and send text tokens — no audio processing needed.
    This cuts perceived latency from ~2-3s to ~700-900ms.
    Enabled when TWILIO_CONVERSATION_RELAY_ENABLED=true in .env.
    """
    from app.voice.conversation_relay import handle_conversation_relay
    await handle_conversation_relay(websocket, conversation_id)


@router.websocket("/browser-voice/{session_id}")
async def websocket_browser_voice(
    websocket: WebSocket,
    session_id: str,
    bot_id: Optional[str] = Query(None, description="Bot ID for embed; voice uses this bot's knowledge base"),
):
    """
    WebSocket endpoint for browser-based voice calls.
    
    When bot_id is provided (e.g. from embed), RAG is scoped to that bot's knowledge bases.
    """
    from app.voice.browser_voice import handle_browser_voice
    await handle_browser_voice(websocket, session_id, bot_id=bot_id)


@router.websocket("/crawl-progress/{source_id}")
async def websocket_crawl_progress(websocket: WebSocket, source_id: str):
    """
    WebSocket endpoint for real-time crawl progress updates.
    
    Clients connect here to receive progress updates for a web crawl.
    
    Message format (outgoing):
    {
        "type": "progress" | "completed" | "error",
        "status": "discovering" | "crawling" | "indexing" | "completed" | "failed",
        "pages_discovered": 5,
        "pages_crawled": 3,
        "pages_indexed": 2,
        "current_url": "https://example.com/page",
        "errors": [],
        "message": "..."
    }
    """
    await crawl_progress_manager.connect(websocket, source_id)
    
    try:
        while True:
            # Keep connection alive, wait for disconnect
            data = await websocket.receive_text()
            # Client can send "ping" to keep alive
            if data == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        crawl_progress_manager.disconnect(websocket, source_id)


@router.websocket("/voice/{session_id}")
async def websocket_voice(websocket: WebSocket, session_id: str):
    """
    WebSocket endpoint for voice signaling.
    
    This handles:
    - LiveKit token requests
    - Voice state synchronization
    - Transcript streaming
    """
    await manager.connect(websocket, session_id)
    
    async with AsyncSessionLocal() as db:
        try:
            while True:
                data = await websocket.receive_text()
                message = json.loads(data)
                
                if message.get("type") == "request_token":
                    # Generate LiveKit token
                    from app.voice.livekit_handler import generate_room_token
                    
                    room_name = f"voice_{session_id}"
                    token = await generate_room_token(
                        room_name=room_name,
                        participant_name=message.get("name", "User"),
                    )
                    
                    await manager.send_message(session_id, {
                        "type": "token",
                        "token": token,
                        "room": room_name,
                        "livekit_url": settings.livekit_url.replace("ws://", "wss://").replace("localhost", "127.0.0.1"),
                    })
                
                elif message.get("type") == "transcript":
                    # Incoming transcript chunk (from STT)
                    content = message.get("content", "")
                    is_final = message.get("is_final", False)
                    
                    if is_final and content:
                        # Process as user message
                        orchestrator = manager.get_orchestrator(session_id)
                        if orchestrator:
                            await orchestrator.process_user_message(content, {"source": "voice"})
                
                elif message.get("type") == "end_call":
                    # End voice call
                    orchestrator = manager.get_orchestrator(session_id)
                    if orchestrator:
                        await orchestrator.end_conversation()
                    break
                    
        except WebSocketDisconnect:
            pass
        except Exception as e:
            await manager.send_message(session_id, {
                "type": "error",
                "content": str(e),
            })
        finally:
            manager.disconnect(session_id)


@router.websocket("/agent/{agent_id}")
async def websocket_agent(websocket: WebSocket, agent_id: str):
    """
    WebSocket endpoint for human agents.
    
    Allows agents to:
    - Receive real-time notifications for new escalations
    - Send/receive messages in conversations they control
    - Get updates when users send messages
    
    Message format (incoming):
    {
        "type": "message" | "take_control" | "pass_control" | "typing" | "ping",
        "conversation_id": "...",
        "content": "...",
        "summary": "..."  // for pass_control
    }
    
    Message format (outgoing):
    {
        "type": "escalation" | "user_message" | "agent_joined" | "pong" | "error",
        "conversation_id": "...",
        "message": {...},
        "reason": "..."
    }
    """
    await agent_manager.connect(websocket, agent_id)
    
    async with AsyncSessionLocal() as db:
        try:
            # Update agent status to available
            from sqlalchemy import select
            from app.models.agent import HumanAgent, AgentSession
            
            agent_result = await db.execute(
                select(HumanAgent).where(HumanAgent.id == agent_id)
            )
            agent = agent_result.scalar_one_or_none()
            
            if not agent:
                await websocket.send_json({"type": "error", "message": "Agent not found"})
                return
            
            agent.is_available = True
            agent.current_status = "available"
            agent.last_active_at = datetime.utcnow()
            
            # Create session record
            session = AgentSession(
                agent_id=agent_id,
                session_id=str(uuid.uuid4()),
                is_active=True,
            )
            db.add(session)
            await db.commit()
            
            # Send connection confirmation
            await websocket.send_json({
                "type": "connected",
                "agent_id": agent_id,
                "agent_name": agent.name,
            })

            from app.api.routes.agent_dashboard import get_agent_portal_counts

            qc, ac = await get_agent_portal_counts(db, agent_id)
            await websocket.send_json({
                "type": "queue_updated",
                "count": qc,
                "active_count": ac,
                "timestamp": datetime.utcnow().isoformat(),
            })

            # Message loop
            while True:
                data = await websocket.receive_text()
                message = json.loads(data)
                msg_type = message.get("type")
                
                if msg_type == "ping":
                    await websocket.send_json({"type": "pong"})
                    agent.last_active_at = datetime.utcnow()
                    session.last_seen = datetime.utcnow()
                    await db.commit()
                
                elif msg_type == "message":
                    # Agent sending a message
                    conversation_id = message.get("conversation_id")
                    content = message.get("content")
                    
                    if conversation_id and content:
                        # Create message in DB
                        conv_result = await db.execute(
                            select(Conversation).where(Conversation.id == conversation_id)
                        )
                        conversation = conv_result.scalar_one_or_none()
                        
                        if conversation and conversation.assigned_agent_id == agent_id:
                            msg = Message(
                                conversation_id=conversation_id,
                                role="agent",
                                content=content,
                                sender_agent_id=agent_id,
                                sender_name=agent.name,
                            )
                            db.add(msg)
                            conversation.agent_messages_count = (conversation.agent_messages_count or 0) + 1
                            await db.commit()
                            await db.refresh(msg)
                            
                            # Relay to user via their session
                            user_session = agent_manager.get_user_session(conversation_id)
                            if user_session and user_session in manager.active_connections:
                                await manager.send_message(user_session, {
                                    "type": "message",
                                    "role": "agent",
                                    "content": content,
                                    "sender_name": agent.name,
                                    "created_at": msg.created_at.isoformat(),
                                })
                            
                            # Confirm to agent
                            await websocket.send_json({
                                "type": "message_sent",
                                "message": msg.to_dict(),
                            })
                
                elif msg_type == "take_control":
                    # Agent taking control of a conversation
                    conversation_id = message.get("conversation_id")
                    if conversation_id:
                        from app.api.routes.agent_dashboard import take_control
                        try:
                            result = await take_control(conversation_id, agent_id, db)
                            
                            # Track this conversation
                            user_session = message.get("user_session_id")
                            agent_manager.track_conversation(agent_id, conversation_id, user_session)
                            
                            # Notify user
                            if user_session and user_session in manager.active_connections:
                                await manager.send_message(user_session, {
                                    "type": "agent_joined",
                                    "agent_name": agent.name,
                                    "message": f"You're now connected with {agent.name}",
                                })
                            
                            await websocket.send_json({
                                "type": "control_taken",
                                "conversation": result,
                            })
                        except Exception as e:
                            await websocket.send_json({
                                "type": "error",
                                "message": str(e),
                            })
                
                elif msg_type == "pass_control":
                    # Agent passing control back to AI
                    conversation_id = message.get("conversation_id")
                    summary = message.get("summary")
                    
                    if conversation_id:
                        conv_result = await db.execute(
                            select(Conversation).where(Conversation.id == conversation_id)
                        )
                        conversation = conv_result.scalar_one_or_none()
                        
                        if conversation and conversation.assigned_agent_id == agent_id:
                            conversation.control_mode = "ai"
                            conversation.agent_left_at = datetime.utcnow()
                            conversation.state = ConversationState.ANSWERING
                            
                            # Add context message
                            context_msg = Message(
                                conversation_id=conversation_id,
                                role="system",
                                content=f"Human agent {agent.name} handled this conversation. Summary: {summary or 'Agent finished assisting.'}",
                            )
                            db.add(context_msg)
                            await db.commit()
                            
                            # Untrack
                            agent_manager.untrack_conversation(agent_id, conversation_id)
                            
                            # Notify user
                            user_session = agent_manager.get_user_session(conversation_id)
                            if user_session and user_session in manager.active_connections:
                                await manager.send_message(user_session, {
                                    "type": "agent_left",
                                    "message": "You're now chatting with our AI assistant again.",
                                })
                            
                            await websocket.send_json({
                                "type": "control_passed",
                                "conversation_id": conversation_id,
                            })
                
                elif msg_type == "typing":
                    # Agent is typing - relay to user
                    conversation_id = message.get("conversation_id")
                    if conversation_id:
                        user_session = agent_manager.get_user_session(conversation_id)
                        if user_session and user_session in manager.active_connections:
                            await manager.send_message(user_session, {
                                "type": "agent_typing",
                            })

                elif msg_type == "viewing_conversation":
                    conversation_id = message.get("conversation_id")
                    if conversation_id:
                        # First try in-memory
                        user_session = agent_manager.conversation_sessions.get(conversation_id)
                        # If not found, look up from DB using conversation's session_id
                        if not user_session:
                            try:
                                conv_result = await db.execute(
                                    select(Conversation).where(Conversation.id == conversation_id)
                                )
                                conv = conv_result.scalar_one_or_none()
                                if conv and conv.session_id:
                                    user_session = conv.session_id
                                    agent_manager.conversation_sessions[conversation_id] = user_session
                            except Exception as e:
                                print(f"viewing_conversation: DB lookup failed: {e}")
                        print(f"viewing_conversation: agent={agent_id} conv={conversation_id} user_session={user_session}")
                        agent_manager.track_conversation(agent_id, conversation_id, user_session)
            
                    
        except WebSocketDisconnect:
            pass
        except Exception as e:
            try:
                await websocket.send_json({
                    "type": "error",
                    "message": str(e),
                })
            except:
                pass
        finally:
            # Update agent status to unavailable
            try:
                agent_result = await db.execute(
                    select(HumanAgent).where(HumanAgent.id == agent_id)
                )
                agent = agent_result.scalar_one_or_none()
                if agent:
                    agent.is_available = False
                    agent.current_status = "offline"
                    await db.commit()
            except:
                pass
            
            agent_manager.disconnect(agent_id, websocket)


@router.websocket("/admin/leads/{admin_id}")
async def websocket_admin_leads(websocket: WebSocket, admin_id: str):
    """Push `leads_updated` when leads change for this admin (admin panel real-time list)."""
    from app.api.admin_leads_realtime import admin_leads_manager, notify_leads_updated_for_admin

    await admin_leads_manager.connect(websocket, admin_id)
    try:
        await notify_leads_updated_for_admin(admin_id)
        while True:
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
                if msg.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
            except Exception:
                pass
    except WebSocketDisconnect:
        pass
    finally:
        admin_leads_manager.disconnect(websocket, admin_id)
