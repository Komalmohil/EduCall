"""
Bolna AI outbound call provider.

Uses Bolna's /call API to place voice AI calls. Bolna handles STT, LLM, and TTS
to reduce latency. Configure agents and knowledge bases in the Bolna dashboard;
map our bot_id to Bolna agent_id via DEFAULT_BOLNA_AGENT_ID or BOLNA_BOT_AGENT_IDS.
"""

import json
import logging
from typing import Optional, Dict, Any

import httpx

from app.config import settings
from app.telephony.base import CallResult

logger = logging.getLogger(__name__)


def get_bolna_agent_id_for_bot(bot_id: Optional[str]) -> Optional[str]:
    """Resolve Bolna agent UUID for our bot. Uses BOLNA_BOT_AGENT_IDS map or DEFAULT_BOLNA_AGENT_ID. Prefers os.environ so Docker env_file is used."""
    import os
    default = (os.environ.get("DEFAULT_BOLNA_AGENT_ID") or "").strip() or getattr(settings, "default_bolna_agent_id", None)
    if not bot_id:
        return default
    raw = getattr(settings, "bolna_bot_agent_ids", None) or ""
    if not raw:
        return default
    try:
        mapping = json.loads(raw)
        return mapping.get(bot_id) or default
    except (json.JSONDecodeError, TypeError):
        return default


class BolnaProvider:
    """Place outbound calls via Bolna Voice AI API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
    ):
        self.api_key = api_key or settings.bolna_api_key
        self.base_url = (base_url or getattr(settings, "bolna_base_url", "https://api.bolna.ai")).rstrip("/")

    def _check_configured(self):
        if not self.api_key or not self.api_key.strip():
            raise ValueError("Bolna not configured. Set BOLNA_API_KEY in .env.")

    async def start_outbound_call(
        self,
        agent_id: str,
        to_number: str,
        from_number: Optional[str] = None,
        user_data: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> CallResult:
        """
        Start an outbound voice AI call via Bolna.

        Args:
            agent_id: Bolna agent UUID (create in Bolna dashboard; attach KB there).
            to_number: Recipient E.164 phone number.
            from_number: Caller ID (E.164). Use your Twilio number if linked in Bolna.
            user_data: Optional dict for agent prompt variables (e.g. {customer_name}).

        Returns:
            CallResult with execution_id as call_sid on success.
        """
        self._check_configured()
        url = f"{self.base_url}/call"
        headers = {
            "Authorization": f"Bearer {self.api_key.strip()}",
            "Content-Type": "application/json",
        }
        payload = {
            "agent_id": agent_id,
            "recipient_phone_number": to_number.strip(),
        }
        # Only send from_phone_number if you have linked that number in Bolna (Twilio/Plivo).
        # Otherwise omit it so Bolna uses the agent's default caller ID.
        if from_number and str(from_number).strip():
            payload["from_phone_number"] = str(from_number).strip()
        if user_data:
            payload["user_data"] = user_data
            kc = user_data.get("knowledge_context") if isinstance(user_data, dict) else None
            if kc:
                logger.info("Bolna call payload: user_data includes knowledge_context (%d chars)", len(str(kc)))
            else:
                logger.warning("Bolna call payload: user_data has no knowledge_context — agent may not use app KB")

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(url, json=payload, headers=headers)
        except Exception as e:
            logger.warning("Bolna outbound call request failed: %s", e)
            return CallResult(success=False, error=str(e))

        if resp.status_code != 200:
            try:
                body = resp.json()
                err_msg = body.get("message") or body.get("error") or resp.text
            except Exception:
                err_msg = resp.text or f"HTTP {resp.status_code}"
            logger.warning("Bolna API error: %s", err_msg)
            return CallResult(success=False, error=err_msg)

        try:
            data = resp.json()
            execution_id = data.get("execution_id") or data.get("call_id")
            status = data.get("status") or "queued"
            if execution_id:
                return CallResult(
                    success=True,
                    call_sid=execution_id,
                    status=status,
                    metadata={"message": data.get("message"), "status": status},
                )
            return CallResult(success=False, error="Bolna response missing execution_id")
        except Exception as e:
            return CallResult(success=False, error=str(e))
