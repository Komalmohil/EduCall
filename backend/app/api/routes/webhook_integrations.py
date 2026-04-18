"""
Webhook Integrations — Admin CRUD + public lead ingestion endpoint.

Admin routes (require X-Admin-Id header):
    GET    /api/admin/integrations                    list all
    POST   /api/admin/integrations                    create
    PATCH  /api/admin/integrations/{id}               update name / description / mappings / is_active
    DELETE /api/admin/integrations/{id}               delete
    POST   /api/admin/integrations/{id}/regenerate-token   rotate secret
    POST   /api/admin/integrations/{id}/test-parse    parse a sample payload (dry-run, no DB write)

Public endpoint (token-authenticated, no session required):
    POST   /api/webhooks/lead/{token}                 receive lead payload from external platform
"""

import json
import logging
import secrets
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin_id
from app.db.database import get_db, AsyncSessionLocal
from app.models.lead import Lead, LeadStatus
from app.models.webhook_integration import WebhookIntegration
from app.models.lead_integration import LeadIntegration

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

# ── Two routers: one requires auth, one is public ─────────────────────────────
admin_router = APIRouter()   # mounted at /api/admin/integrations
public_router = APIRouter()  # mounted at /api/webhooks

# ── Field-alias auto-detection ────────────────────────────────────────────────
# Maps our canonical field → list of common names used by external platforms.
# Matching is case-insensitive.
FIELD_ALIASES: Dict[str, List[str]] = {
    "first_name": [
        "first_name", "fname", "firstName", "first", "given_name",
        "givenName", "given-name", "firstname", "forename",
    ],
    "last_name": [
        "last_name", "lname", "lastName", "last", "surname",
        "family_name", "familyName", "family-name", "lastname", "sn",
    ],
    "name": [
        "name", "full_name", "fullName", "full-name", "contact_name",
        "contactName", "display_name", "displayName",
    ],
    "email": [
        "email", "email_address", "emailAddress", "email-address",
        "mail", "e_mail", "e-mail",
    ],
    "phone": [
        "phone", "phone_number", "phoneNumber", "phone-number", "mobile",
        "mobile_number", "mobileNumber", "cell", "tel", "telephone",
        "contact_number", "contactNumber",
    ],
    "company": [
        "company", "company_name", "companyName", "company-name",
        "organization", "organisation", "org", "business",
        "business_name", "businessName",
    ],
    "country": ["country", "country_code", "countryCode", "nation"],
    "notes": ["notes", "message", "comments", "comment", "description", "note", "body"],
    "page_url": ["page_url", "pageUrl", "url", "source_url", "sourceUrl", "landing_page", "landingPage"],
    "utm_source": ["utm_source", "utmSource"],
    "utm_medium": ["utm_medium", "utmMedium"],
    "utm_campaign": ["utm_campaign", "utmCampaign"],
}

# Fields that resolve to canonical Lead columns
OUR_FIELDS = set(FIELD_ALIASES.keys()) | {"first_name", "last_name"}


def _flatten(obj: Any, prefix: str = "", depth: int = 0, max_depth: int = 3) -> Dict[str, Any]:
    """Flatten a nested dict up to max_depth levels (e.g. {contact: {email: ...}})."""
    result: Dict[str, Any] = {}
    if not isinstance(obj, dict) or depth >= max_depth:
        return {prefix: obj} if prefix else {}
    for k, v in obj.items():
        full_key = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict) and depth < max_depth - 1:
            result.update(_flatten(v, full_key, depth + 1, max_depth))
        else:
            result[full_key] = v
    return result


def _resolve(
    flat: Dict[str, Any],
    our_field: str,
    custom_mappings: Dict[str, str],
) -> Optional[str]:
    """
    Resolve a value for `our_field` from the flattened payload.

    Priority:
    1. Custom mapping: find a key whose mapping == our_field
    2. Auto-detection: check alias list (case-insensitive key match)
    """
    flat_lower: Dict[str, Any] = {k.lower(): v for k, v in flat.items()}

    # 1. Custom mappings (exact key, case-insensitive)
    for their_key, target in custom_mappings.items():
        if target == our_field:
            val = flat_lower.get(their_key.lower())
            if val is not None and str(val).strip():
                return str(val).strip()

    # 2. Auto-detection via aliases
    for alias in FIELD_ALIASES.get(our_field, [our_field]):
        val = flat_lower.get(alias.lower())
        if val is not None and str(val).strip():
            return str(val).strip()

    return None


def parse_payload(
    raw: Dict[str, Any],
    custom_mappings: Dict[str, str],
) -> Dict[str, Optional[str]]:
    """
    Convert an arbitrary external payload into our lead field dict.

    Returns a dict with keys matching Lead model fields plus a special
    `_parse_notes` key listing which aliases were matched.
    """
    flat = _flatten(raw)

    first = _resolve(flat, "first_name", custom_mappings)
    last = _resolve(flat, "last_name", custom_mappings)
    full = _resolve(flat, "name", custom_mappings)

    # Build name: prefer explicit first+last; fall back to full; fall back to either part
    if first and last:
        name = f"{first} {last}".strip()
    elif full:
        name = full
    elif first:
        name = first
    elif last:
        name = last
    else:
        name = None

    return {
        "name": name,
        "email": _resolve(flat, "email", custom_mappings),
        "phone": _resolve(flat, "phone", custom_mappings),
        "company": _resolve(flat, "company", custom_mappings),
        "country": _resolve(flat, "country", custom_mappings),
        "notes": _resolve(flat, "notes", custom_mappings),
        "page_url": _resolve(flat, "page_url", custom_mappings),
        "utm_source": _resolve(flat, "utm_source", custom_mappings),
        "utm_medium": _resolve(flat, "utm_medium", custom_mappings),
        "utm_campaign": _resolve(flat, "utm_campaign", custom_mappings),
    }


# ── Pydantic models ───────────────────────────────────────────────────────────

class IntegrationCreate(BaseModel):
    name: str
    description: Optional[str] = None
    field_mappings: Optional[Dict[str, str]] = None


class IntegrationUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    field_mappings: Optional[Dict[str, str]] = None
    is_active: Optional[bool] = None


class TestParseRequest(BaseModel):
    payload: Dict[str, Any]


# ── Admin CRUD routes ─────────────────────────────────────────────────────────

@admin_router.get("", summary="List webhook integrations")
async def list_integrations(
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(WebhookIntegration)
            .where(WebhookIntegration.admin_id == admin_id)
            .order_by(WebhookIntegration.created_at.desc())
        )
    ).scalars().all()
    return [r.to_dict() for r in rows]


@admin_router.post("", summary="Create webhook integration", status_code=201)
async def create_integration(
    body: IntegrationCreate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    integration = WebhookIntegration(
        admin_id=admin_id,
        name=body.name.strip(),
        description=(body.description or "").strip() or None,
        token=secrets.token_urlsafe(32),
        field_mappings=body.field_mappings or {},
    )
    db.add(integration)
    await db.flush()
    return integration.to_dict()


@admin_router.patch("/{integration_id}", summary="Update integration")
async def update_integration(
    integration_id: str,
    body: IntegrationUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    row = await _get_owned(integration_id, admin_id, db)
    if body.name is not None:
        row.name = body.name.strip()
    if body.description is not None:
        row.description = body.description.strip() or None
    if body.field_mappings is not None:
        row.field_mappings = body.field_mappings
    if body.is_active is not None:
        row.is_active = body.is_active
    row.updated_at = datetime.utcnow()
    await db.flush()
    return row.to_dict()


@admin_router.delete("/{integration_id}", summary="Delete integration", status_code=204)
async def delete_integration(
    integration_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    row = await _get_owned(integration_id, admin_id, db)
    await db.delete(row)


@admin_router.post("/{integration_id}/regenerate-token", summary="Rotate webhook secret token")
async def regenerate_token(
    integration_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    row = await _get_owned(integration_id, admin_id, db)
    row.token = secrets.token_urlsafe(32)
    row.updated_at = datetime.utcnow()
    await db.flush()
    return {"token": row.token}


@admin_router.post("/{integration_id}/test-parse", summary="Dry-run parse a sample payload")
async def test_parse(
    integration_id: str,
    body: TestParseRequest,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """
    Parse a sample payload using the integration's field mappings and
    return what lead fields would be extracted — without writing anything.
    """
    row = await _get_owned(integration_id, admin_id, db)
    parsed = parse_payload(body.payload, row.field_mappings or {})
    missing = [f for f in ("name", "email", "phone") if not parsed.get(f)]
    return {
        "parsed_fields": parsed,
        "missing_required": missing,
        "would_succeed": len(missing) == 0,
    }


# ── Public webhook receiver ───────────────────────────────────────────────────

@public_router.post("/lead/{token}", summary="Receive lead from external platform")
async def receive_lead(token: str, request: Request):
    """
    Public endpoint — no authentication except the URL token.
    Accepts JSON or form-encoded payloads.
    """
    # Parse body — accept JSON or form data
    content_type = request.headers.get("content-type", "")
    try:
        if "application/json" in content_type:
            raw: Dict[str, Any] = await request.json()
        elif "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
            form = await request.form()
            raw = dict(form)
        else:
            # Try JSON first, fall back to form
            try:
                raw = await request.json()
            except Exception:
                form = await request.form()
                raw = dict(form)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse request body: {exc}")

    if not isinstance(raw, dict):
        raise HTTPException(status_code=400, detail="Payload must be a JSON object or form data")

    _log_webhook_snapshot(
        "webhook_integrations",
        "incoming_payload",
        {
            "token": token,
            "content_type": content_type,
            "payload": raw,
        },
    )

    async with AsyncSessionLocal() as db:
        # Look up integration by token
        result = await db.execute(
            select(WebhookIntegration).where(WebhookIntegration.token == token)
        )
        integration = result.scalar_one_or_none()

        if not integration:
            raise HTTPException(status_code=404, detail="Webhook not found")
        if not integration.is_active:
            raise HTTPException(status_code=403, detail="Webhook is disabled")

        # Parse fields
        parsed = parse_payload(raw, integration.field_mappings or {})

        _log_webhook_snapshot(
            "webhook_integrations",
            "parsed_payload",
            {
                "integration_id": str(integration.id),
                "integration_name": integration.name,
                "field_mappings": integration.field_mappings or {},
                "parsed": parsed,
            },
        )

        # Validate required fields
        missing = [f for f in ("name", "email", "phone") if not parsed.get(f)]
        if missing:
            logger.warning(
                "Webhook %s (%s): missing required fields %s in payload keys %s",
                integration.id, integration.name, missing, list(raw.keys()),
            )
            raise HTTPException(
                status_code=422,
                detail={
                    "error": "Missing required fields",
                    "missing": missing,
                    "hint": (
                        "Configure field mappings in Admin → Integrations, or ensure your "
                        "platform sends: " + ", ".join(missing)
                    ),
                    "received_keys": list(raw.keys()),
                },
            )

        # Create lead
        lead = Lead(
            admin_id=integration.admin_id,
            name=parsed["name"],
            email=parsed["email"],
            phone=parsed["phone"],
            company=parsed.get("company"),
            country=parsed.get("country"),
            notes=parsed.get("notes"),
            page_url=parsed.get("page_url"),
            utm_source=parsed.get("utm_source"),
            utm_medium=parsed.get("utm_medium"),
            utm_campaign=parsed.get("utm_campaign"),
            source="webhook",
            status=LeadStatus.NEW,
        )
        db.add(lead)
        await db.flush()  # Get lead ID

        # Extract custom fields (anything not in standard Lead columns)
        STANDARD_FIELDS = {
            "name", "email", "phone", "company", "country", "notes", "page_url",
            "utm_source", "utm_medium", "utm_campaign", "first_name", "last_name"
        }
        
        custom_fields = {}
        flat_keys = {k.lower(): k for k in raw.keys()}
        
        for key in raw.keys():
            key_lower = key.lower()
            # Check if this key maps to any standard field (via aliases or field_mappings)
            is_standard = False
            
            # Check via field mappings
            if integration.field_mappings:
                for their_key, target in integration.field_mappings.items():
                    if their_key.lower() == key_lower and target in STANDARD_FIELDS:
                        is_standard = True
                        break
            
            # Check via FIELD_ALIASES
            for standard_field, aliases in FIELD_ALIASES.items():
                if key_lower in [alias.lower() for alias in aliases]:
                    is_standard = True
                    break
            
            # If not standard, add to custom fields
            if not is_standard and key_lower not in STANDARD_FIELDS:
                custom_fields[key] = raw[key]

        _log_webhook_snapshot(
            "webhook_integrations",
            "lead_candidate",
            {
                "integration_id": str(integration.id),
                "integration_name": integration.name,
                "name": parsed["name"],
                "email": parsed["email"],
                "phone": parsed["phone"],
                "company": parsed.get("company"),
                "country": parsed.get("country"),
                "notes": parsed.get("notes"),
                "custom_fields": custom_fields,
            },
        )
        
        # Store custom fields in lead_integration table
        if custom_fields:
            lead_integration = LeadIntegration(
                lead_id=lead.id,
                webhook_integration_id=integration.id,
                custom_fields=json.dumps(custom_fields),
                raw_payload=json.dumps(raw),
            )
            db.add(lead_integration)

        # Update integration stats
        integration.last_received_at = datetime.utcnow()
        integration.total_received = (integration.total_received or 0) + 1
        integration.updated_at = datetime.utcnow()

        await db.commit()
        await db.refresh(lead)

        from app.api.admin_leads_realtime import notify_leads_updated_for_lead

        await notify_leads_updated_for_lead(str(lead.id))

    logger.info(
        "Webhook %s (%s): lead created %s (%s)",
        integration.id, integration.name, lead.id, lead.email,
    )

    # Trigger background qualification + outbound call scheduling (non-blocking)
    try:
        from app.api.routes.leads import qualify_lead_background
        import asyncio
        asyncio.create_task(qualify_lead_background(str(lead.id)))
    except Exception:
        pass

    return {
        "status": "ok",
        "lead_id": lead.id,
        "message": f"Lead '{lead.name}' created successfully",
    }


# ── Helper ────────────────────────────────────────────────────────────────────

async def _get_owned(
    integration_id: str, admin_id: str, db: AsyncSession
) -> WebhookIntegration:
    result = await db.execute(
        select(WebhookIntegration).where(
            WebhookIntegration.id == integration_id,
            WebhookIntegration.admin_id == admin_id,
        )
    )
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Integration not found")
    return row
