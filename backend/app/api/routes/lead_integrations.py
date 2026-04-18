"""
Custom webhook integrations.

Admin CRUD:
/api/admin/lead/integrations

Public lead receiver:
/api/lead/integrations/webhooks/lead/{token}
"""

import json
import logging
import secrets
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin_leads_realtime import notify_leads_updated_for_lead
from app.api.deps import require_admin_id
from app.api.routes.leads import qualify_lead_background
from app.db.database import get_db
from app.models.lead import Lead
from app.models.webhook_integration import WebhookIntegration

logger = logging.getLogger(__name__)


def _log_webhook_snapshot(route_name: str, stage: str, payload: Dict[str, Any]) -> None:
    """Emit structured webhook logs to compare payload flow across endpoints."""
    try:
        logger.info(
            "[%s] %s: %s",
            route_name,
            stage,
            json.dumps(payload, default=str, ensure_ascii=True),
        )
    except Exception:
        logger.info("[%s] %s: %s", route_name, stage, str(payload))

router = APIRouter(prefix="/lead/integrations")

DEFAULT_TARGET_FIELDS = ["name", "email", "phone", "country"]

FIELD_ALIASES: Dict[str, List[str]] = {
    "name": [
        "name",
        "full_name", "fullname", "fullName",
        "first_name", "firstname", "firstName",
        "last_name", "lastname", "lastName",
        "contact_name", "contactName",
    ],
    "email": [
        "email",
        "email_address", "emailAddress",
        "mail",
        "contact_email", "contactEmail",
    ],
    "phone": [
        "phone",
        "phone_number", "phoneNumber",
        "mobile", "mobile_number", "mobileNumber",
        "contact_number", "contactNumber",
        "whatsapp", "whatsapp_number", "whatsappNumber",
    ],
    "company": [
        "company",
        "company_name", "companyName",
        "organization", "organisation",
        "business_name", "businessName",
    ],
    "country": [
        "country",
        "country_name", "countryName",
        "location_country", "location.country",
    ],
}

REQUIRED_FIELDS = ["name", "email", "phone", "country"]

QUALIFICATION_FIELDS = [
    "projecttype",
    "budgetrange",
    "timeline",
    "servicesneeded",
    "description",
]


def _flatten(obj: Any, prefix: str = "") -> Dict[str, Any]:
    result: Dict[str, Any] = {}

    if isinstance(obj, dict):
        for k, v in obj.items():
            full_key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                result.update(_flatten(v, full_key))
            elif isinstance(v, list):
                result[full_key] = v
                for idx, item in enumerate(v):
                    if isinstance(item, dict):
                        result.update(_flatten(item, f"{full_key}.{idx}"))
            else:
                result[full_key] = v

    return result


def _normalize_key(key: str) -> str:
    return "".join(ch.lower() for ch in str(key) if ch.isalnum())


def _stringify(value: Any) -> Optional[str]:
    if value is None:
        return None

    if isinstance(value, str):
        value = value.strip()
        return value or None

    if isinstance(value, list):
        cleaned = [str(v).strip() for v in value if str(v).strip()]
        return ", ".join(cleaned) if cleaned else None

    value = str(value).strip()
    return value or None


def _build_lookup(flat: Dict[str, Any]) -> Dict[str, Any]:
    lookup: Dict[str, Any] = {}
    for key, value in flat.items():
        lookup[key] = value
        lookup[_normalize_key(key)] = value
    return lookup


def _find_by_aliases(lookup: Dict[str, Any], aliases: List[str]) -> Optional[str]:
    for alias in aliases:
        if alias in lookup:
            return _stringify(lookup[alias])

        normalized = _normalize_key(alias)
        if normalized in lookup:
            return _stringify(lookup[normalized])

    return None


def parse_payload(
    raw: Dict[str, Any], mappings: Dict[str, str]
) -> Tuple[Dict[str, Optional[str]], Dict[str, Any]]:
    flat = _flatten(raw)
    lookup = _build_lookup(flat)

    result: Dict[str, Optional[str]] = {
        "name": None,
        "email": None,
        "phone": None,
        "company": None,
        "country": None,
        "projecttype": None,
        "budgetrange": None,
        "timeline": None,
        "servicesneeded": None,
        "description": None,
    }

    # 1) Apply explicit user mappings first
    for source_field, target_field in (mappings or {}).items():
        if target_field not in result:
            continue

        value = None
        if source_field in lookup:
            value = lookup[source_field]
        else:
            normalized_source = _normalize_key(source_field)
            value = lookup.get(normalized_source)

        parsed = _stringify(value)
        if parsed:
            result[target_field] = parsed

    # 2) Fallback to aliases for the standard/common fields
    for target_field, aliases in FIELD_ALIASES.items():
        if result.get(target_field):
            continue

        aliased = _find_by_aliases(lookup, aliases)
        if aliased:
            result[target_field] = aliased

    return result, flat


class Create(BaseModel):
    name: str
    description: Optional[str] = None
    field_mappings: Optional[Dict[str, str]] = None


class Update(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    field_mappings: Optional[Dict[str, str]] = None


@router.get("")
async def list_integrations(
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(WebhookIntegration).where(WebhookIntegration.admin_id == admin_id)
        )
    ).scalars().all()
    return [r.to_dict() for r in rows]


@router.post("")
async def create_integration(
    body: Create,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    integration = WebhookIntegration(
        admin_id=admin_id,
        name=body.name,
        description=body.description if body.description is not None else None,
        token=secrets.token_urlsafe(32),
        field_mappings=body.field_mappings or {},
    )
    db.add(integration)
    await db.flush()
    return integration.to_dict()


@router.patch("/{integration_id}")
async def update_integration(
    integration_id: str,
    body: Update,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(WebhookIntegration).where(
            WebhookIntegration.id == integration_id,
            WebhookIntegration.admin_id == admin_id,
        )
    )
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Not found")

    if body.name is not None:
        row.name = body.name
    if body.description is not None:
        row.description = body.description
    if body.field_mappings is not None:
        row.field_mappings = body.field_mappings

    await db.flush()
    return row.to_dict()


@router.delete("/{integration_id}")
async def delete_integration(
    integration_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(WebhookIntegration).where(
            WebhookIntegration.id == integration_id,
            WebhookIntegration.admin_id == admin_id,
        )
    )
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Not found")

    await db.delete(row)
    await db.flush()
    return {"deleted": True}


@router.post("/{integration_id}/regenerate-token")
async def regenerate_token(
    integration_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(WebhookIntegration).where(
            WebhookIntegration.id == integration_id,
            WebhookIntegration.admin_id == admin_id,
        )
    )
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Not found")

    row.token = secrets.token_urlsafe(32)
    await db.flush()
    return row.to_dict()


@router.get("/{integration_id}/schema")
async def get_integration_schema(
    integration_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(WebhookIntegration).where(
            WebhookIntegration.id == integration_id,
            WebhookIntegration.admin_id == admin_id,
        )
    )
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Not found")

    saved_mappings = row.field_mappings or {}
    return {
        "default_target_fields": DEFAULT_TARGET_FIELDS,
        "aliases": FIELD_ALIASES,
        "saved_mappings": saved_mappings,
    }


@router.post("/webhooks/lead/{token}")
async def receive_lead_webhook(
    token: str,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Body must be a JSON object")

    _log_webhook_snapshot(
        "integration_webhook",
        "incoming_payload",
        {
            "token": token,
            "content_type": request.headers.get("content-type"),
            "payload": body,
        },
    )

    result = await db.execute(
        select(WebhookIntegration).where(WebhookIntegration.token == token)
    )
    integration = result.scalar_one_or_none()
    if not integration:
        raise HTTPException(status_code=404, detail="Invalid webhook token")

    mapped, flat = parse_payload(body, integration.field_mappings or {})

    _log_webhook_snapshot(
        "integration_webhook",
        "mapped_payload",
        {
            "integration_id": str(integration.id),
            "integration_name": integration.name,
            "field_mappings": integration.field_mappings or {},
            "mapped": mapped,
            "flattened_keys": list(flat.keys()),
        },
    )

    missing = [field for field in REQUIRED_FIELDS if not mapped.get(field)]
    if missing:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Missing required fields after mapping",
                "missing_fields": missing,
                "default_target_fields": DEFAULT_TARGET_FIELDS,
                "aliases": FIELD_ALIASES,
                "received_keys": list(flat.keys()),
            },
        )

    custom_fields: Dict[str, Any] = {}
    mapped_source_fields = set((integration.field_mappings or {}).keys())

    for key, value in flat.items():
        if key not in mapped_source_fields:
            custom_fields[key] = value

    qualification_answers: Dict[str, Any] = {}
    for key in QUALIFICATION_FIELDS:
        value = mapped.get(key)
        if value in (None, "", []):
            value = custom_fields.get(key) or flat.get(key)
        if value not in (None, "", []):
            qualification_answers[key] = value

    _log_webhook_snapshot(
        "integration_webhook",
        "lead_candidate",
        {
            "integration_id": str(integration.id),
            "integration_name": integration.name,
            "name": mapped["name"],
            "email": mapped["email"],
            "phone": mapped["phone"],
            "company": mapped.get("company"),
            "country": mapped.get("country"),
            "qualification_answers": qualification_answers,
            "custom_fields": custom_fields,
        },
    )

    lead = Lead(
        admin_id=integration.admin_id,
        name=mapped["name"],
        email=mapped["email"],
        phone=mapped["phone"],
        company=mapped.get("company"),
        country=mapped.get("country"),
        source="webhook",
        is_test="false",
        qualification_answers=qualification_answers,
    )

    db.add(lead)
    await db.commit()
    await db.refresh(lead)

    try:
        from app.models.lead_integration import LeadIntegration

        db.add(
            LeadIntegration(
                lead_id=str(lead.id),
                webhook_integration_id=str(integration.id),
                custom_fields=json.dumps(custom_fields),
                raw_payload=json.dumps(body),
            )
        )
        integration.total_received = (integration.total_received or 0) + 1
        integration.last_received_at = datetime.utcnow()
        await db.commit()
    except Exception as e:
        logger.warning("LeadIntegration/custom_fields save skipped: %s", e)
        await db.rollback()

    await notify_leads_updated_for_lead(str(lead.id))
    background_tasks.add_task(qualify_lead_background, str(lead.id))

    return {
        "id": str(lead.id),
        "status": lead.status.value if hasattr(lead.status, "value") else str(lead.status),
        "message": "Lead accepted and qualification/call flow started",
    }
