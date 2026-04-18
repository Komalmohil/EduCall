"""Shared dependencies for API routes."""

from typing import Optional

from fastapi import Header, HTTPException, Query


def get_admin_id(x_admin_id: Optional[str] = Header(None, alias="X-Admin-Id")) -> Optional[str]:
    """Return admin ID from X-Admin-Id header when present (multi-tenant scoping)."""
    return (x_admin_id or "").strip() or None


def require_admin_id(x_admin_id: Optional[str] = Header(None, alias="X-Admin-Id")) -> str:
    """Require X-Admin-Id header for admin-scoped routes. Raises 401 if missing."""
    admin_id = (x_admin_id or "").strip()
    if not admin_id:
        raise HTTPException(status_code=401, detail="X-Admin-Id header required")
    return admin_id