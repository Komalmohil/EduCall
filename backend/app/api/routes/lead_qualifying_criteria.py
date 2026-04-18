"""Lead qualifying criteria CRUD API (admin)."""

from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.models.lead_qualifying_criteria import LeadQualifyingCriterion
from app.api.deps import require_admin_id

router = APIRouter()


class CriterionCreate(BaseModel):
    """Create lead qualifying criterion."""
    key: str
    label: str
    field_type: str
    options: Optional[List[str]] = None
    required: bool = False
    sort_order: int = 0
    active: bool = True
    rule_type: str = "include"  # "exclude" | "include" | "required"
    lead_field: Optional[str] = None  # e.g. "country", "qa:email_type"


class CriterionUpdate(BaseModel):
    """Update lead qualifying criterion."""
    key: Optional[str] = None
    label: Optional[str] = None
    field_type: Optional[str] = None
    options: Optional[List[str]] = None
    required: Optional[bool] = None
    sort_order: Optional[int] = None
    active: Optional[bool] = None
    rule_type: Optional[str] = None
    lead_field: Optional[str] = None


class CriterionResponse(BaseModel):
    """Lead qualifying criterion response."""
    id: str
    admin_id: Optional[str] = None
    key: str
    label: str
    field_type: str
    options: Optional[List[str]]
    required: bool
    sort_order: int
    active: bool
    rule_type: Optional[str] = None
    lead_field: Optional[str] = None
    created_at: Optional[str]
    updated_at: Optional[str]


@router.get("", response_model=List[CriterionResponse])
async def list_criteria(
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """List lead qualifying criteria for current admin, ordered by sort_order."""
    result = await db.execute(
        select(LeadQualifyingCriterion)
        .where(LeadQualifyingCriterion.admin_id == admin_id)
        .order_by(LeadQualifyingCriterion.sort_order, LeadQualifyingCriterion.created_at)
    )
    items = result.scalars().all()
    return [CriterionResponse(**c.to_dict()) for c in items]


@router.post("", response_model=CriterionResponse)
async def create_criterion(
    data: CriterionCreate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a new lead qualifying criterion for the current admin."""
    criterion = LeadQualifyingCriterion(
        admin_id=admin_id,
        key=data.key,
        label=data.label,
        field_type=data.field_type,
        options=data.options,
        required=data.required,
        sort_order=data.sort_order,
        active=data.active,
        rule_type=data.rule_type or "include",
        lead_field=data.lead_field,
    )
    db.add(criterion)
    await db.commit()
    await db.refresh(criterion)
    return CriterionResponse(**criterion.to_dict())


@router.get("/{criterion_id}", response_model=CriterionResponse)
async def get_criterion(
    criterion_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get a single criterion by id (must belong to current admin)."""
    result = await db.execute(
        select(LeadQualifyingCriterion).where(
            LeadQualifyingCriterion.id == criterion_id,
            LeadQualifyingCriterion.admin_id == admin_id,
        )
    )
    criterion = result.scalar_one_or_none()
    if not criterion:
        raise HTTPException(status_code=404, detail="Criterion not found")
    return CriterionResponse(**criterion.to_dict())


@router.put("/{criterion_id}", response_model=CriterionResponse)
async def update_criterion(
    criterion_id: str,
    data: CriterionUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Update a lead qualifying criterion (must belong to current admin)."""
    result = await db.execute(
        select(LeadQualifyingCriterion).where(
            LeadQualifyingCriterion.id == criterion_id,
            LeadQualifyingCriterion.admin_id == admin_id,
        )
    )
    criterion = result.scalar_one_or_none()
    if not criterion:
        raise HTTPException(status_code=404, detail="Criterion not found")
    update = data.model_dump(exclude_unset=True)
    for k, v in update.items():
        setattr(criterion, k, v)
    await db.commit()
    await db.refresh(criterion)
    return CriterionResponse(**criterion.to_dict())


@router.delete("/{criterion_id}")
async def delete_criterion(
    criterion_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete a lead qualifying criterion (must belong to current admin)."""
    result = await db.execute(
        select(LeadQualifyingCriterion).where(
            LeadQualifyingCriterion.id == criterion_id,
            LeadQualifyingCriterion.admin_id == admin_id,
        )
    )
    criterion = result.scalar_one_or_none()
    if not criterion:
        raise HTTPException(status_code=404, detail="Criterion not found")
    await db.delete(criterion)
    await db.commit()
    return {"ok": True}
