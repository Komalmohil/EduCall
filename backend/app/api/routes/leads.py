"""Lead management API routes."""

import json
import logging
from datetime import datetime, date
from typing import Any, Dict, Optional, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Request, Query
from pydantic import BaseModel, EmailStr, ValidationError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db, AsyncSessionLocal
from app.models.lead import Lead, LeadStatus
from app.models.conversation import Conversation
from app.config import settings
from app.api.deps import require_admin_id, get_admin_id
from app.services.lead_webhook_mappers import (
    get_mapper,
    get_supported_platforms,
    NormalizedLeadPayload,
)

router = APIRouter()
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


class LeadCreate(BaseModel):
    """Lead creation request."""
    name: str
    email: EmailStr
    phone: str
    company: Optional[str] = None
    country: Optional[str] = None
    preferred_contact_time: Optional[str] = None
    
    # Qualification fields
    project_type: Optional[str] = None
    budget_range: Optional[str] = None
    timeline: Optional[str] = None
    services_needed: Optional[List[str]] = None
    description: Optional[str] = None
    
    # Context
    page_url: Optional[str] = None
    utm_source: Optional[str] = None
    utm_medium: Optional[str] = None
    utm_campaign: Optional[str] = None

    # Booking (calendar event link or booking page URL)
    booking_link: Optional[str] = None
    booking_status: Optional[str] = None

    # Test flag
    is_test: bool = False


class LeadUpdate(BaseModel):
    """Lead update request."""
    name: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    company: Optional[str] = None
    status: Optional[LeadStatus] = None
    score: Optional[int] = None
    notes: Optional[str] = None
    qualification_answers: Optional[dict] = None
    booking_link: Optional[str] = None
    booking_status: Optional[str] = None


class LeadResponse(BaseModel):
    """Lead response."""
    id: str
    name: str
    email: str
    phone: str
    company: Optional[str]
    country: Optional[str]
    source: str
    status: str
    score: int
    qualification_answers: dict
    call_attempts: int
    booking_status: Optional[str]
    booking_link: Optional[str]
    notes: Optional[str]
    is_test: str
    is_qualified_lead: Optional[str] = None  # "Yes" | "No" | null (blank)
    created_at: str
    updated_at: Optional[str]


class LeadDetailResponse(LeadResponse):
    """Lead response with custom fields from webhooks."""
    custom_fields: Optional[Dict[str, Any]] = None  # Extra fields from lead_integration table


async def qualify_lead_background(lead_id: str) -> None:
    """
    Run qualification engine in background.
    If qualified, attempt the outbound call immediately (no delay/queue).
    If outside business hours, the caller auto-reschedules to next valid window.
    """
    from app.services.lead_qualification import run_qualification
    from app.telephony.outbound import OutboundCaller
    from app.api.admin_leads_realtime import notify_leads_updated_for_lead
    from uuid import UUID

    try:
        async with AsyncSessionLocal() as session:
            try:
                result = await run_qualification(lead_id, session, update_lead=True)
                if not result.get("qualified"):
                    logger.info("Lead %s not qualified — no call scheduled", lead_id)
                    return

                # Skip if already called (e.g. duplicate webhook submission)
                if getattr(settings, "outbound_skip_if_already_called", True):
                    r = await session.execute(select(Lead).where(Lead.id == lead_id))
                    lead = r.scalar_one_or_none()
                    if lead and (lead.call_attempts or 0) > 0:
                        logger.info("Lead %s already called (%d attempts) — skipping", lead_id, lead.call_attempts)
                        return

                # Call immediately — no artificial delay.
                # If outside business hours, OutboundCaller reschedules automatically.
                caller = OutboundCaller(session)
                success = await caller.make_call(UUID(lead_id))
                if success:
                    logger.info("Lead %s: outbound call placed immediately after qualification", lead_id)
                else:
                    logger.info("Lead %s: call deferred (outside business hours or Twilio error) — queued for retry", lead_id)
            except Exception as e:
                logger.exception("Background qualification failed for lead %s: %s", lead_id, e)
    finally:
        try:
            await notify_leads_updated_for_lead(lead_id)
        except Exception:
            pass


async def trigger_outbound_call(lead_id: str, db: AsyncSession):
    """Background task to trigger outbound call after delay."""
    # Import here to avoid circular imports
    from app.telephony.outbound import schedule_outbound_call
    await schedule_outbound_call(lead_id, db)


@router.post("", response_model=LeadResponse)
async def create_lead(
    lead_data: LeadCreate,
    background_tasks: BackgroundTasks,
    admin_id: Optional[str] = Depends(get_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """
    Create a new lead and optionally trigger outbound call.
    
    This endpoint is used by the test lead form and production integrations.
    Lead is never created without valid phone and email.
    """
    from app.services.lead_qualification import _validate_phone as validate_phone
    if not validate_phone(lead_data.phone):
        raise HTTPException(
            status_code=400,
            detail="Invalid phone: number must include country code (e.g. +91, +1) and at least 10 digits.",
        )
    # Build qualification answers from optional fields
    qualification_answers = {}
    if lead_data.project_type:
        qualification_answers["project_type"] = lead_data.project_type
    if lead_data.budget_range:
        qualification_answers["budget_range"] = lead_data.budget_range
    if lead_data.timeline:
        qualification_answers["timeline"] = lead_data.timeline
    if lead_data.services_needed:
        qualification_answers["services_needed"] = lead_data.services_needed
    if lead_data.description:
        qualification_answers["description"] = lead_data.description
    
    # Create lead (admin_id scopes to admin when X-Admin-Id header sent, e.g. from admin panel)
    lead = Lead(
        admin_id=admin_id,
        name=lead_data.name,
        email=lead_data.email,
        phone=lead_data.phone,
        company=lead_data.company,
        country=lead_data.country,
        preferred_contact_time=lead_data.preferred_contact_time,
        qualification_answers=qualification_answers,
        page_url=lead_data.page_url,
        utm_source=lead_data.utm_source,
        utm_medium=lead_data.utm_medium,
        utm_campaign=lead_data.utm_campaign,
        booking_link=lead_data.booking_link,
        booking_status=lead_data.booking_status,
        is_test="true" if lead_data.is_test else "false",
        source="test_form" if lead_data.is_test else "website",
    )
    
    db.add(lead)
    await db.commit()
    await db.refresh(lead)

    from app.api.admin_leads_realtime import notify_leads_updated_for_lead

    await notify_leads_updated_for_lead(str(lead.id))

    # Run qualification automatically in background (sets is_qualified_lead to Yes/No)
    background_tasks.add_task(qualify_lead_background, str(lead.id))

    return LeadResponse(**lead.to_dict())


class WebhookLeadResponse(BaseModel):
    """Response from lead webhook: id and optional qualified (pending when async)."""
    id: str
    qualified: Optional[str] = None  # "Yes" | "No" | null (pending)


def _get_webhook_secret_for_platform(platform: str) -> Optional[str]:
    """Return configured webhook secret for platform, or None if not configured."""
    key = (platform or "").strip().lower()
    if key == "hubspot":
        return getattr(settings, "lead_webhook_secret_hubspot", None)
    if key == "zoho":
        return getattr(settings, "lead_webhook_secret_zoho", None)
    return None


@router.post(
    "/webhook",
    response_model=WebhookLeadResponse,
    status_code=201,
    summary="Create lead from external platform webhook",
    description=(
        "Accept lead payloads from HubSpot, Zoho, etc. Pass platform as query param (e.g. ?platform=hubspot). "
        "Body is raw JSON; it is mapped to internal schema, validated, then a lead is created with source=platform "
        "and qualification runs in the background. Optional: set X-Webhook-Secret header or query param 'secret' "
        "and configure LEAD_WEBHOOK_SECRET_* in env; if configured and mismatch, returns 401."
    ),
    responses={
        201: {"description": "Lead created; qualification runs async (qualified in response is null)."},
        400: {"description": "Unsupported platform, invalid JSON, mapping failed, or validation failed (required: name, email, phone; valid email)."},
        401: {"description": "Webhook secret configured for this platform but missing or invalid."},
    },
)
async def lead_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    platform: str = Query(..., description="Platform identifier: hubspot, zoho, etc."),
    secret: Optional[str] = Query(None, description="Optional webhook secret (if configured for this platform)"),
    db: AsyncSession = Depends(get_db),
):
    """
    Create a lead from an external platform webhook. Maps body to normalized schema, validates,
    creates lead with source=platform, runs qualification in background, returns 201 with lead id.
    """
    # 1) Resolve optional secret (header or query)
    incoming_secret = secret or request.headers.get("X-Webhook-Secret") or request.headers.get("x-webhook-secret")
    expected_secret = _get_webhook_secret_for_platform(platform)
    if expected_secret and (not incoming_secret or incoming_secret.strip() != expected_secret.strip()):
        raise HTTPException(status_code=401, detail="Invalid or missing webhook secret")

    # 2) Unknown platform
    mapper = get_mapper(platform)
    if not mapper:
        supported = ", ".join(get_supported_platforms())
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported platform: {platform}. Supported: {supported}",
        )

    # 3) Parse body
    try:
        body: Dict[str, Any] = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Body must be a JSON object")

    _log_webhook_snapshot(
        "lead_webhook",
        "incoming_payload",
        {
            "platform": platform,
            "content_type": request.headers.get("content-type"),
            "payload": body,
        },
    )

    # 4) Map to normalized payload
    try:
        normalized = mapper(body)
    except Exception as e:
        logger.exception("Webhook mapper failed for platform=%s: %s", platform, e)
        raise HTTPException(status_code=400, detail="Failed to map payload for this platform")

    _log_webhook_snapshot(
        "lead_webhook",
        "normalized_payload",
        {
            "platform": platform,
            "normalized": normalized,
        },
    )

    # 5) Validate (required name, email, phone; email format; max lengths)
    try:
        payload = NormalizedLeadPayload.model_validate(normalized)
    except ValidationError as e:
        errors = []
        for err in e.errors():
            loc = ".".join(str(x) for x in err.get("loc", []))
            msg = err.get("msg", "Invalid")
            errors.append(f"{loc}: {msg}")
        raise HTTPException(
            status_code=400,
            detail={"message": "Validation failed", "errors": errors},
        )

    # 6) Build qualification_answers and create lead (same shape as create_lead)
    qualification_answers: Dict[str, Any] = {}
    if payload.project_type:
        qualification_answers["project_type"] = payload.project_type
    if payload.budget_range:
        qualification_answers["budget_range"] = payload.budget_range
    if payload.timeline:
        qualification_answers["timeline"] = payload.timeline
    if payload.services_needed:
        qualification_answers["services_needed"] = payload.services_needed
    if payload.description:
        qualification_answers["description"] = payload.description

    _log_webhook_snapshot(
        "lead_webhook",
        "lead_candidate",
        {
            "platform": platform,
            "name": payload.name,
            "email": payload.email,
            "phone": payload.phone,
            "company": payload.company,
            "country": payload.country,
            "qualification_answers": qualification_answers,
        },
    )

    source_value = (platform or "webhook").strip().lower()
    lead = Lead(
        name=payload.name,
        email=payload.email,
        phone=payload.phone,
        company=payload.company,
        country=payload.country,
        preferred_contact_time=payload.preferred_contact_time,
        qualification_answers=qualification_answers,
        page_url=payload.page_url,
        utm_source=payload.utm_source,
        utm_medium=payload.utm_medium,
        utm_campaign=payload.utm_campaign,
        booking_link=payload.booking_link,
        booking_status=payload.booking_status,
        is_test="false",
        source=source_value,
    )
    db.add(lead)
    await db.commit()
    await db.refresh(lead)

    from app.api.admin_leads_realtime import notify_leads_updated_for_lead

    await notify_leads_updated_for_lead(str(lead.id))

    # 7) Run qualification in background
    background_tasks.add_task(qualify_lead_background, str(lead.id))

    return WebhookLeadResponse(id=str(lead.id), qualified=None)


@router.get("", response_model=List[LeadResponse])
async def list_leads(
    status: Optional[LeadStatus] = None,
    is_test: Optional[bool] = None,
    is_qualified_lead: Optional[str] = None,  # "Yes" | "No" | "blank"
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = 50,
    offset: int = 0,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """List leads for current admin. Excludes leads from chat bookings (they appear in Chat Logs)."""
    query = select(Lead).where(Lead.admin_id == admin_id).order_by(Lead.created_at.desc())
    # Exclude leads created from chat widget bookings; those are shown in Chat Logs only
    query = query.where(Lead.source != "chat_booking")

    if status:
        query = query.where(Lead.status == status)
    if is_test is not None:
        query = query.where(Lead.is_test == ("true" if is_test else "false"))
    if is_qualified_lead is not None:
        if is_qualified_lead == "blank":
            query = query.where((Lead.is_qualified_lead == None) | (Lead.is_qualified_lead == ""))
        else:
            query = query.where(Lead.is_qualified_lead == is_qualified_lead)
    if date_from is not None:
        query = query.where(Lead.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to is not None:
        end_of_day = datetime.combine(date_to, datetime.max.time())
        query = query.where(Lead.created_at <= end_of_day)

    query = query.limit(limit).offset(offset)
    result = await db.execute(query)
    leads = result.scalars().all()
    
    return [LeadResponse(**lead.to_dict()) for lead in leads]


@router.get("/{lead_id}", response_model=LeadResponse)
async def get_lead(lead_id: UUID, admin_id: str = Depends(require_admin_id), db: AsyncSession = Depends(get_db)):
    """Get a specific lead by ID (must belong to current admin)."""
    result = await db.execute(select(Lead).where(Lead.id == str(lead_id), Lead.admin_id == admin_id))
    lead = result.scalar_one_or_none()
    
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    
    return LeadResponse(**lead.to_dict())


@router.get("/{lead_id}/details", response_model=LeadDetailResponse)
async def get_lead_details(
    lead_id: UUID, 
    admin_id: str = Depends(require_admin_id), 
    db: AsyncSession = Depends(get_db)
):
    """Get a specific lead by ID with custom fields from webhooks."""
    from app.models.lead_integration import LeadIntegration
    import json
    
    result = await db.execute(select(Lead).where(Lead.id == str(lead_id), Lead.admin_id == admin_id))
    lead = result.scalar_one_or_none()
    
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    
    # Get custom fields from lead_integration
    custom_fields = {}
    integration_result = await db.execute(
        select(LeadIntegration).where(LeadIntegration.lead_id == str(lead_id))
    )
    integration = integration_result.scalar_one_or_none()
    
    if integration and integration.custom_fields:
        try:
            custom_fields = json.loads(integration.custom_fields)
        except:
            pass
    
    # Combine lead data with custom fields
    lead_dict = lead.to_dict()
    lead_dict['custom_fields'] = custom_fields
    
    return LeadDetailResponse(**lead_dict)


@router.patch("/{lead_id}", response_model=LeadResponse)
async def update_lead(
    lead_id: UUID,
    lead_data: LeadUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Update a lead (must belong to current admin)."""
    result = await db.execute(select(Lead).where(Lead.id == str(lead_id), Lead.admin_id == admin_id))
    lead = result.scalar_one_or_none()
    
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    
    # Update fields
    update_data = lead_data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        if value is not None:
            setattr(lead, field, value)
    
    lead.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(lead)

    from app.api.admin_leads_realtime import notify_leads_updated_for_lead

    await notify_leads_updated_for_lead(str(lead.id))

    return LeadResponse(**lead.to_dict())


class QualifyResponse(BaseModel):
    """Response from lead qualification."""
    qualified: bool
    reason: str
    criteria_results: Optional[List[dict]] = None
    openai_decision: Optional[dict] = None


@router.post("/{lead_id}/qualify", response_model=QualifyResponse)
async def qualify_lead(
    lead_id: UUID,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
    update_lead: bool = True,
):
    """Run qualification engine for a lead (rule-based + OpenAI) and optionally update lead.is_qualified_lead."""
    result = await db.execute(select(Lead).where(Lead.id == str(lead_id), Lead.admin_id == admin_id))
    lead = result.scalar_one_or_none()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    from app.services.lead_qualification import run_qualification
    from app.api.admin_leads_realtime import notify_leads_updated_for_lead

    result = await run_qualification(str(lead_id), db, update_lead=update_lead)
    await notify_leads_updated_for_lead(str(lead_id))
    return QualifyResponse(**result)


@router.delete("/{lead_id}")
async def delete_lead(lead_id: UUID, admin_id: str = Depends(require_admin_id), db: AsyncSession = Depends(get_db)):
    """Delete a lead (must belong to current admin). Unlinks any conversations that reference this lead first."""
    result = await db.execute(select(Lead).where(Lead.id == str(lead_id), Lead.admin_id == admin_id))
    lead = result.scalar_one_or_none()

    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    admin_id = str(lead.admin_id) if lead.admin_id else None

    # Unlink conversations that reference this lead so the delete does not violate FK
    await db.execute(update(Conversation).where(Conversation.lead_id == str(lead_id)).values(lead_id=None))
    await db.delete(lead)
    await db.commit()

    from app.api.admin_leads_realtime import notify_leads_updated_for_admin

    if admin_id:
        await notify_leads_updated_for_admin(admin_id)

    return {"message": "Lead deleted successfully"}


@router.get("/stats/overview")
async def get_lead_stats(admin_id: str = Depends(require_admin_id), db: AsyncSession = Depends(get_db)):
    """Get lead statistics overview for current admin. Excludes chat_booking leads (counted in Chat Logs)."""
    from sqlalchemy import func

    base_filter = (Lead.admin_id == admin_id) & (Lead.source != "chat_booking")
    # Total leads (excluding chat-originated bookings)
    total_result = await db.execute(select(func.count(Lead.id)).select_from(Lead).where(base_filter))
    total = total_result.scalar()
    
    # Leads by status (excluding chat_booking)
    status_query = select(Lead.status, func.count(Lead.id)).where(base_filter).group_by(Lead.status)
    status_result = await db.execute(status_query)
    by_status = {str(row[0].value): row[1] for row in status_result.all()}

    # Test vs production (excluding chat_booking)
    test_result = await db.execute(
        select(func.count(Lead.id)).where(base_filter, Lead.is_test == "true")
    )
    test_count = test_result.scalar()
    
    return {
        "total": total,
        "by_status": by_status,
        "test_leads": test_count,
        "production_leads": total - test_count,
    }
