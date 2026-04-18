"""WebSocket fan-out for admin Leads UI: push when leads change (no polling)."""

import logging
from typing import Dict, Set

from fastapi import WebSocket
from sqlalchemy import select

from app.db.database import AsyncSessionLocal
from app.models.lead import Lead

logger = logging.getLogger(__name__)


class AdminLeadsConnectionManager:
    """One or more browser tabs per admin_id."""

    def __init__(self) -> None:
        self.connections: Dict[str, Set[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, admin_id: str) -> None:
        await websocket.accept()
        if admin_id not in self.connections:
            self.connections[admin_id] = set()
        self.connections[admin_id].add(websocket)

    def disconnect(self, websocket: WebSocket, admin_id: str) -> None:
        if admin_id not in self.connections:
            return
        self.connections[admin_id].discard(websocket)
        if not self.connections[admin_id]:
            del self.connections[admin_id]

    async def broadcast(self, admin_id: str, message: dict) -> None:
        if admin_id not in self.connections:
            return
        dead: Set[WebSocket] = set()
        for ws in self.connections[admin_id]:
            try:
                await ws.send_json(message)
            except Exception:
                dead.add(ws)
        for ws in dead:
            self.disconnect(ws, admin_id)


admin_leads_manager = AdminLeadsConnectionManager()


async def notify_leads_updated_for_lead(lead_id: str) -> None:
    """Notify dashboards for the admin that owns this lead (no-op if lead missing / no admin)."""
    try:
        async with AsyncSessionLocal() as db:
            r = await db.execute(select(Lead.admin_id).where(Lead.id == lead_id))
            admin_id = r.scalar_one_or_none()
        if not admin_id:
            return
        await admin_leads_manager.broadcast(
            str(admin_id),
            {"type": "leads_updated", "lead_id": lead_id},
        )
    except Exception as e:
        logger.debug("notify_leads_updated_for_lead: %s", e)


async def notify_leads_updated_for_admin(admin_id: str) -> None:
    if not admin_id:
        return
    try:
        await admin_leads_manager.broadcast(
            str(admin_id),
            {"type": "leads_updated", "lead_id": None},
        )
    except Exception as e:
        logger.debug("notify_leads_updated_for_admin: %s", e)
