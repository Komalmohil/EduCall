"""
Lead webhook: platform-specific mappers from external payloads to normalized lead schema.
Each mapper takes raw webhook body (dict) and returns a dict compatible with NormalizedLeadPayload.
"""

import logging
from typing import Any, Callable, Dict, List, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

logger = logging.getLogger(__name__)

# Max lengths aligned with Lead model (name 255, email 255, phone 50, company 255, country 100)
NAME_MAX = 255
EMAIL_MAX = 255
PHONE_MAX = 50
COMPANY_MAX = 255
COUNTRY_MAX = 100


class NormalizedLeadPayload(BaseModel):
    """
    Internal schema for webhook lead payloads after mapping.
    Required: name, email, phone (non-empty). Optional fields match Lead + qualification_answers.
    """
    name: str = Field(..., min_length=1, max_length=NAME_MAX)
    email: EmailStr = Field(..., max_length=EMAIL_MAX)
    phone: str = Field(..., min_length=1, max_length=PHONE_MAX)
    company: Optional[str] = Field(None, max_length=COMPANY_MAX)
    country: Optional[str] = Field(None, max_length=COUNTRY_MAX)
    preferred_contact_time: Optional[str] = None
    project_type: Optional[str] = None
    budget_range: Optional[str] = None
    timeline: Optional[str] = None
    services_needed: Optional[List[str]] = None
    description: Optional[str] = None
    page_url: Optional[str] = None
    utm_source: Optional[str] = None
    utm_medium: Optional[str] = None
    utm_campaign: Optional[str] = None
    booking_link: Optional[str] = None
    booking_status: Optional[str] = None

    @field_validator("name", "phone", mode="before")
    @classmethod
    def strip_strings(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip()
        return v

    @field_validator("email", mode="before")
    @classmethod
    def strip_email(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip()
        return v


def _str(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _first(*candidates: Any) -> Optional[str]:
    for c in candidates:
        if c is not None and _str(c):
            return _str(c)
    return None


def _get_first(body: Dict[str, Any], *keys: str) -> Optional[str]:
    """Return the first non-empty value from body for the given keys (case-sensitive)."""
    return _first(*(body.get(k) for k in keys))


def normalize_hubspot(body: Dict[str, Any]) -> Dict[str, Any]:
    """
    Map HubSpot form/submission payload to normalized lead schema.
    Common fields: firstname, lastname, email, phone, company, country/address, message.
    """
    first = body.get("firstname") or body.get("first_name")
    last = body.get("lastname") or body.get("last_name")
    name = _first(
        body.get("name"),
        (f"{_str(first)} {_str(last)}".strip() if (first or last) else None),
        body.get("fullname"),
        body.get("full_name"),
    ) or ""

    email = _first(
        body.get("email"),
        body.get("Email"),
    ) or ""

    phone = _first(
        body.get("phone"),
        body.get("mobilephone") or body.get("mobile_phone"),
        body.get("phone_number"),
        body.get("telephone"),
    ) or ""

    company = _get_first(
        body,
        "company", "Company", "COMPANY",
        "companyname", "CompanyName", "company_name", "Company Name",
    )

    country = _get_first(
        body,
        "country", "Country", "COUNTRY",
        "country_name", "Country Name",
    ) or (body.get("address", {}).get("country") if isinstance(body.get("address"), dict) else None)

    message = _first(
        body.get("message"),
        body.get("description"),
        body.get("Description"),
        body.get("notes"),
        body.get("comments"),
        body.get("project details"),
        body.get("Project details"),
        body.get("project_details"),
        body.get("Project Details"),
    )

    # HubSpot sometimes sends project_type, budget, etc. as form fields
    project_type = _first(body.get("project_type"), body.get("projecttype"))
    budget_range = _first(body.get("budget_range"), body.get("budget"), body.get("budgetrange"))
    timeline = _first(body.get("timeline"))
    description = message or _first(body.get("description"))

    services_needed = body.get("services_needed")
    if isinstance(services_needed, list):
        services_needed = [str(x).strip() for x in services_needed if x]
    elif isinstance(services_needed, str) and services_needed.strip():
        services_needed = [s.strip() for s in services_needed.split(",") if s.strip()]
    else:
        services_needed = None

    return {
        "name": name[:NAME_MAX] if name else "",
        "email": email[:EMAIL_MAX] if email else "",
        "phone": phone[:PHONE_MAX] if phone else "",
        "company": (company or "")[:COMPANY_MAX] if company else None,
        "country": (country or "")[:COUNTRY_MAX] if country else None,
        "preferred_contact_time": _first(body.get("preferred_contact_time")) or None,
        "project_type": project_type or None,
        "budget_range": budget_range or None,
        "timeline": timeline or None,
        "services_needed": services_needed,
        "description": description or None,
        "page_url": _first(body.get("page_url"), body.get("pageUrl")) or None,
        "utm_source": _first(body.get("utm_source"), body.get("utmSource")) or None,
        "utm_medium": _first(body.get("utm_medium"), body.get("utmMedium")) or None,
        "utm_campaign": _first(body.get("utm_campaign"), body.get("utmCampaign")) or None,
        "booking_link": _first(body.get("booking_link")) or None,
        "booking_status": _first(body.get("booking_status")) or None,
    }


def normalize_zoho(body: Dict[str, Any]) -> Dict[str, Any]:
    """
    Map Zoho CRM/Forms payload to normalized lead schema.
    Zoho field names vary; common: Contact Name, Email, Phone, Company, Country, Project Details.
    """
    name = _first(
        body.get("name"),
        body.get("Name"),
        body.get("Contact Name"),
        body.get("contact_name"),
        body.get("Full Name"),
        body.get("full_name"),
        body.get("First Name") and body.get("Last Name") and f"{body.get('First Name')} {body.get('Last Name')}".strip(),
    ) or ""

    email = _first(
        body.get("email"),
        body.get("Email"),
        body.get("Email Id"),
        body.get("email_id"),
    ) or ""

    phone = _first(
        body.get("phone"),
        body.get("Phone"),
        body.get("Mobile"),
        body.get("Phone Number"),
        body.get("phone_number"),
    ) or ""

    company = _get_first(
        body,
        "company", "Company", "COMPANY",
        "companyname", "CompanyName", "company_name", "Company Name",
    )

    country = _get_first(
        body,
        "country", "Country", "COUNTRY",
        "country_name", "Country Name",
    )

    description = _first(
        body.get("description"),
        body.get("Description"),
        body.get("Project Details"),
        body.get("project_details"),
        body.get("project details"),
        body.get("Project details"),
        body.get("Message"),
        body.get("message"),
        body.get("Notes"),
        body.get("notes"),
    )

    project_type = _first(body.get("project_type"), body.get("Project Type"))
    budget_range = _first(body.get("budget_range"), body.get("Budget"), body.get("Budget Range"))
    timeline = _first(body.get("timeline"), body.get("Timeline"))

    services_needed = body.get("services_needed") or body.get("Services Needed")
    if isinstance(services_needed, list):
        services_needed = [str(x).strip() for x in services_needed if x]
    elif isinstance(services_needed, str) and services_needed.strip():
        services_needed = [s.strip() for s in services_needed.split(",") if s.strip()]
    else:
        services_needed = None

    return {
        "name": name[:NAME_MAX] if name else "",
        "email": email[:EMAIL_MAX] if email else "",
        "phone": phone[:PHONE_MAX] if phone else "",
        "company": (company or "")[:COMPANY_MAX] if company else None,
        "country": (country or "")[:COUNTRY_MAX] if country else None,
        "preferred_contact_time": _first(body.get("preferred_contact_time")) or None,
        "project_type": project_type or None,
        "budget_range": budget_range or None,
        "timeline": timeline or None,
        "services_needed": services_needed,
        "description": description or None,
        "page_url": _first(body.get("page_url")) or None,
        "utm_source": _first(body.get("utm_source")) or None,
        "utm_medium": _first(body.get("utm_medium")) or None,
        "utm_campaign": _first(body.get("utm_campaign")) or None,
        "booking_link": _first(body.get("booking_link")) or None,
        "booking_status": _first(body.get("booking_status")) or None,
    }


# Registry: platform id -> mapper function (raw body -> normalized dict)
_PLATFORM_MAPPERS: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {
    "hubspot": normalize_hubspot,
    "zoho": normalize_zoho,
}


def get_mapper(platform: str) -> Optional[Callable[[Dict[str, Any]], Dict[str, Any]]]:
    """Return the mapper for the given platform (e.g. 'hubspot', 'zoho'), or None if unsupported."""
    if not platform or not isinstance(platform, str):
        return None
    key = platform.strip().lower()
    return _PLATFORM_MAPPERS.get(key)


def get_supported_platforms() -> List[str]:
    """Return list of supported platform identifiers."""
    return list(_PLATFORM_MAPPERS.keys())
