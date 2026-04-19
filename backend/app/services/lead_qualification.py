"""Admissions applicant qualification engine: rule-based checks + OpenAI final decision.

Criteria checklist (in order):
1. Valid phone — number must include country code (e.g. +91, +1) and at least 10 digits.
2. Valid email — valid format and not placeholder/spam domain.
3. Excluded countries — from DB criteria (rule_type=exclude, lead_field=country).
4. Other DB criteria (include/required) then OpenAI final decision.
"""

import json
import logging
import re
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

from app.config import settings
from app.models.lead import LeadStatus


@dataclass
class LeadQualifyingCriterion:
    key: str
    label: str
    options: List[str]
    active: bool = True
    sort_order: int = 0
    rule_type: Optional[str] = None
    lead_field: Optional[str] = None

logger = logging.getLogger(__name__)


# Country code: + followed by 1–4 digits (e.g. +1, +91, +44, +971)
_PHONE_COUNTRY_CODE_RE = re.compile(r"\+[0-9]{1,4}")


# Domains that indicate placeholder/non-genuine email (lowercase)
_FAKE_EMAIL_DOMAINS = frozenset([
    "example.com", "example.org", "example.net", "example.edu", "example.co.uk",
    "test.com", "test.org", "mailinator.com", "tempmail.com", "fake.com",
    "sample.com", "placeholder.com", "noreply.com", "no-reply.com",
])


def _is_likely_fake_email(email: Optional[str]) -> bool:
    """True if email domain is in the placeholder/non-genuine blocklist."""
    if not email or not isinstance(email, str):
        return False
    parts = email.strip().lower().split("@")
    if len(parts) != 2:
        return False
    domain = parts[1].strip()
    return domain in _FAKE_EMAIL_DOMAINS


def _is_likely_fake_name(name: Optional[str]) -> bool:
    """True if name looks like a placeholder (too short, test/asdf, or only digits)."""
    if not name or not isinstance(name, str):
        return False
    s = name.strip()
    if len(s) < 2:
        return True
    lower = s.lower()
    if lower in ("test", "asdf", "noreply", "demo", "sample", "unknown", "na", "n/a"):
        return True
    if s.isdigit():
        return True
    return False


def _validate_phone(phone: Optional[str]) -> bool:
    """
    Valid phone: must have at least 10 digits and include a country code (e.g. +91, +1).
    Phone is treated separately; country code must be in the number, not only in a country field.
    """
    if not phone or not isinstance(phone, str):
        return False
    digits = "".join(c for c in phone if c.isdigit())
    if len(digits) < 10:
        return False
    has_country_code = bool(_PHONE_COUNTRY_CODE_RE.search(phone))
    return has_country_code


def _validate_email(email: Optional[str]) -> bool:
    """Valid email: basic format check (local@domain.tld)."""
    if not email or not isinstance(email, str):
        return False
    return bool(re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", email.strip()))


def _system_criteria_results(lead) -> List[Dict[str, Any]]:
    """
    Criteria checklist (evaluated first, in order):
    1. Valid phone (with country code in the number)
    2. Valid email (format and not placeholder/spam domain)
    Excluded countries are evaluated via DB criteria (rule_type=exclude, lead_field=country).
    """
    phone_ok = _validate_phone(lead.phone)
    email_format_ok = _validate_email(lead.email)
    fake_email = _is_likely_fake_email(lead.email)
    email_ok = email_format_ok and not fake_email
    return [
        {
            "criterion_key": "valid_phone",
            "criterion_label": "Valid phone (with country code)",
            "rule_type": "required",
            "lead_value": None,
            "passed": phone_ok,
        },
        {
            "criterion_key": "valid_email",
            "criterion_label": "Valid email",
            "rule_type": "required",
            "lead_value": None,
            "passed": email_ok,
        },
    ]


def _infer_rule_type(criterion: LeadQualifyingCriterion) -> str:
    """
    Infer effective rule_type from criterion. Label/key indicating 'excluded' always
    wins (so 'Excluded countries' is exclude even if rule_type was saved as include).
    Otherwise uses stored rule_type, then key/label heuristics.
    """
    key = (criterion.key or "").strip().lower()
    key_normalized = key.replace(" ", "_")
    label = (criterion.label or "").strip().lower()
    # Label/key indicating excluded behavior always wins (over stored "include")
    if key == "exclude" or "excluded" in label:
        return "exclude"
    if key_normalized in ("excluded_countries", "exclude_countries") or "excluded" in key_normalized:
        return "exclude"
    r = (criterion.rule_type or "").strip().lower()
    if r in ("exclude", "include", "required"):
        return r
    if "required" in key or "required" in label:
        return "required"
    return "include"


def _infer_lead_field(criterion: LeadQualifyingCriterion) -> Optional[str]:
    """
    Infer effective lead_field from criterion. Uses stored lead_field if set;
    otherwise infers from key/label (e.g. country, email type, intention -> appropriate field).
    """
    field = (criterion.lead_field or "").strip()
    if field:
        return field
    key = (criterion.key or "").strip().lower().replace(" ", "_")
    label = (criterion.label or "").strip().lower()
    # country / countries / excluded countries
    if "country" in key or "country" in label or "countries" in label:
        return "country"
    # email type
    if "email_type" in key or "email type" in label:
        return "qa:email_type"
    if key == "email":
        return "qa:email_type"
    # intention
    if "intention" in key or "intention" in label:
        return "qa:intention"
    # default: assume key is the qualification_answers key
    if key:
        return f"qa:{key}"
    return None


def _resolve_lead_value(
    lead,
    criterion: LeadQualifyingCriterion,
    effective_lead_field: Optional[str] = None,
) -> Any:
    """
    Resolve the lead value for a criterion using lead_field or effective_lead_field,
    or fallback to qualification_answers[key]. Returns a value that can be compared.
    """
    field = (effective_lead_field or criterion.lead_field or "").strip()
    qa = lead.qualification_answers or {}

    if field == "country":
        val = lead.country
        return (val or "").strip() or None
    if field.startswith("qa:") or field.startswith("qualification_answers."):
        key = field.split(":", 1)[-1].split(".", 1)[-1].strip()
        val = qa.get(key)
        if isinstance(val, list):
            return [str(x).strip() for x in val] if val else None
        return (str(val).strip() if val is not None else None) or None
    if field:
        # Direct attribute on lead
        if hasattr(lead, field):
            val = getattr(lead, field)
            return (str(val).strip() if val is not None else None) or None
        # Try qualification_answers[field]
        val = qa.get(field)
        if isinstance(val, list):
            return [str(x).strip() for x in val] if val else None
        return (str(val).strip() if val is not None else None) or None

    # Fallback: use criterion key from qualification_answers
    val = qa.get(criterion.key)
    if isinstance(val, list):
        return [str(x).strip() for x in val] if val else None
    return (str(val).strip() if val is not None else None) or None


def _check_criterion(
    lead,
    criterion: LeadQualifyingCriterion,
) -> Tuple[bool, Optional[str], Optional[Dict]]:
    """
    Evaluate one criterion. Returns (passed, reason_if_failed, result_dict).
    Uses inferred rule_type and lead_field when not set on the criterion.
    """
    effective_rule_type = _infer_rule_type(criterion)
    effective_lead_field = _infer_lead_field(criterion)
    value = _resolve_lead_value(lead, criterion, effective_lead_field=effective_lead_field)
    options = criterion.options or []
    rule = effective_rule_type
    label = criterion.label or criterion.key

    result = {
        "criterion_key": criterion.key,
        "criterion_label": label,
        "rule_type": rule,
        "lead_value": value,
        "passed": True,
    }

    if rule == "required":
        if value is None or (isinstance(value, str) and not value) or (isinstance(value, list) and not value):
            result["passed"] = False
            return False, f"{label}: value required but missing or empty", result
        return True, None, result

    if rule == "exclude":
        # Disqualify if lead value is in options
        if value is None:
            return True, None, result  # no value -> no exclusion match
        if isinstance(value, list):
            if any(str(v).strip() in [str(o).strip() for o in options] for v in value):
                result["passed"] = False
                return False, f"{label}: value excluded", result
        else:
            if str(value).strip() in [str(o).strip() for o in options]:
                result["passed"] = False
                return False, f"{label}: value excluded", result
        return True, None, result

    if rule == "include":
        # Disqualify if options are defined and lead value is not in options
        if not options:
            return True, None, result
        if value is None or (isinstance(value, str) and not value) or (isinstance(value, list) and not value):
            result["passed"] = False
            return False, f"{label}: value required and must be one of allowed options", result
        if isinstance(value, list):
            if not all(str(v).strip() in [str(o).strip() for o in options] for v in value):
                result["passed"] = False
                return False, f"{label}: value not in allowed options", result
        else:
            if str(value).strip() not in [str(o).strip() for o in options]:
                result["passed"] = False
                return False, f"{label}: value not in allowed options", result
        return True, None, result

    return True, None, result


def _build_lead_summary(lead) -> str:
    """Build a short text summary of the inquiry for OpenAI."""
    parts = [
        f"Name: {lead.name}",
        f"Email: {lead.email}",
        f"Organization/Institution: {lead.company or '—'}",
        f"Country: {lead.country or '—'}",
    ]
    if lead.qualification_answers:
        parts.append("Qualification answers: " + json.dumps(lead.qualification_answers))
    if lead.notes:
        parts.append(f"Notes: {lead.notes}")
    if lead.ai_summary:
        parts.append(f"AI summary: {lead.ai_summary}")
    return "\n".join(parts)


def _merge_custom_fields_into_qualification_answers(
    qualification_answers: Dict[str, Any],
    custom_fields: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Promote common webhook custom fields into qualification answers for downstream evaluation."""
    merged = dict(qualification_answers or {})
    if not custom_fields:
        return merged

    alias_map = {
        "projecttype": "project_type",
        "project_type": "project_type",
        "budget": "budget_range",
        "budgetrange": "budget_range",
        "budget_range": "budget_range",
        "timeline": "timeline",
        "servicesneeded": "services_needed",
        "services_needed": "services_needed",
        "description": "description",
    }

    for raw_key, value in custom_fields.items():
        normalized_key = "".join(ch.lower() for ch in str(raw_key) if ch.isalnum() or ch == "_")
        target_key = alias_map.get(normalized_key)
        if not target_key or value in (None, "", []):
            continue
        merged.setdefault(target_key, value)

    return merged


def _build_criteria_context(
    criteria: List[LeadQualifyingCriterion],
    criteria_results: List[Dict[str, Any]],
) -> str:
    """
    Build a short text describing each criterion's meaning and result for OpenAI.
    So the model understands excluded vs included intent and does not contradict rule results.
    """
    lines = ["Criteria and rule results (the lead has already PASSED all of these):"]
    options_fmt = lambda opts: ", ".join(str(o) for o in (opts or [])) or "(none)"
    for c, res in zip(criteria, criteria_results):
        label = (c.label or c.key or "").strip() or res.get("criterion_label", res.get("criterion_key", "—"))
        rule = (res.get("rule_type") or _infer_rule_type(c)).lower()
        lead_val = res.get("lead_value")
        if isinstance(lead_val, list):
            lead_val_str = ", ".join(str(v) for v in lead_val) if lead_val else "(empty)"
        else:
            lead_val_str = str(lead_val) if lead_val is not None else "(empty)"
        opts = c.options or []
        opts_str = options_fmt(opts)
        if rule == "exclude":
            intent = f"Disqualify only if lead value is in [{opts_str}]. Lead passed if value is NOT in this list."
        elif rule == "include":
            intent = f"Lead must have value in [{opts_str}]. Disqualify if value is not in this list."
        elif rule == "required":
            intent = "Lead must provide a non-empty value."
        else:
            intent = f"Lead must have value in [{opts_str}]."
        lines.append(f"- {label}: Intent: {intent} Lead value: {lead_val_str}. Result: Passed.")
    return "\n".join(lines)


def _append_qualification_note(existing_notes: Optional[str], reason: Optional[str]) -> Optional[str]:
    """Append a qualification note once, avoiding duplicate lines across re-runs."""
    if not reason:
        return existing_notes
    note_line = f"[Qualification] {reason.strip()}"
    if existing_notes:
        existing_lines = [line.strip() for line in existing_notes.splitlines() if line.strip()]
        if note_line in existing_lines:
            return existing_notes
        return existing_notes + "\n" + note_line
    return note_line


def _has_minimum_real_lead_signals(lead) -> bool:
    """
    Treat a lead as plausibly real when core identity is valid and there is at least
    some additional business/context signal beyond just phone+email.
    """
    if _is_likely_fake_name(lead.name):
        return False

    qa = lead.qualification_answers or {}
    has_context = any(
        value not in (None, "", [])
        for value in (
            lead.company,
            lead.country,
            qa.get("budget_range"),
            qa.get("project_type"),
            qa.get("timeline"),
            qa.get("services_needed"),
            qa.get("description"),
        )
    )
    return has_context


def _should_override_openai_spam_rejection(lead, openai_decision: Dict[str, Any]) -> bool:
    """
    Guard against subjective false negatives from the model.
    If OpenAI says 'placeholder/spam' but deterministic checks and lead context
    indicate a plausible real lead, prefer the deterministic outcome.
    """
    if openai_decision.get("qualified", False):
        return False

    reason = str(openai_decision.get("reason", "") or "").lower()
    if "placeholder" not in reason and "spam" not in reason and "fake" not in reason:
        return False

    if _is_likely_fake_email(lead.email):
        return False

    return _has_minimum_real_lead_signals(lead)


async def _openai_qualify(lead_summary: str, criteria_context: Optional[str] = None) -> Dict[str, Any]:
    """Call OpenAI to get qualified/reason. Returns { qualified: bool, reason: str }.
    If criteria_context is provided, the lead has passed all rule-based criteria; do not contradict them.
    """
    if not settings.openai_api_key:
        logger.warning("OPENAI_API_KEY not set; returning default not-qualified")
        return {"qualified": False, "reason": "OpenAI not configured; cannot evaluate."}

    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=settings.openai_api_key)
    system = (
        "You are an admissions counselor assistant evaluating whether an inquiry looks like a genuine prospective student "
        "and is worth a counselor follow-up. Respond with a JSON object only (no markdown, no explanation), "
        "with exactly two keys: \"qualified\" (boolean) and \"reason\" (string). "
        "qualified: true if the inquiry appears genuine and has enough admissions intent/context for follow-up; false otherwise. "
        "reason: one short sentence explaining your decision. "
        "Treat the inquiry as not qualified if any information looks spammy, fake, or placeholder "
        "(e.g. example/test emails like @example.com, fake/test names, nonsense description). "
        "Do not treat a normal personal email address (such as Gmail) or a short but plausible real first name by itself as spam."
    )
    if criteria_context:
        system += (
            " The lead has ALREADY PASSED all rule-based criteria listed in the user message. "
            "Do NOT contradict those results: e.g. do not say 'not in allowed options' or 'country not allowed' "
            "when the criterion was 'Excluded countries' and the lead passed (their country was not in the excluded list). "
            "Excluded = disqualify only if value IS in the list; Included = disqualify if value is NOT in the list. "
            "Base your qualified/reason on the same intent as the criteria and only add reasoning consistent with those rules."
        )
    user_content = lead_summary
    if criteria_context:
        user_content = criteria_context + "\n\n---\n\nLead information:\n" + lead_summary
    model_id = (getattr(settings, "lead_qualification_openai_model", None) or "").strip() or settings.openai_model
    try:
        resp = await client.chat.completions.create(
            model=model_id,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_content},
            ],
            temperature=0,
        )
        content = (resp.choices[0].message.content or "").strip()
        # Strip possible markdown code block
        if content.startswith("```"):
            content = content.split("\n", 1)[-1] if "\n" in content else content[3:]
        if content.endswith("```"):
            content = content.rsplit("```", 1)[0].strip()
        data = json.loads(content)
        qualified = bool(data.get("qualified", False))
        reason = str(data.get("reason", "")) or ("Qualified" if qualified else "Not qualified")
        return {"qualified": qualified, "reason": reason}
    except Exception as e:
        logger.exception("OpenAI qualification call failed: %s", e)
        return {"qualified": False, "reason": f"OpenAI error: {e}"}


async def run_qualification(
    lead_id: str,
    db,
    *,
    update_lead: bool = True,
) -> Dict[str, Any]:
    """
    Run the qualification engine for a lead: rule-based checks then OpenAI.
    Returns dict with qualified, reason, criteria_results, openai_decision.
    If update_lead is True, sets lead.is_qualified_lead to "Yes" or "No".
    Status is not set to qualified (use is_qualified_lead + queued/calling/etc. for pipeline).
    """
    lead_doc = await db["leads"].find_one({"id": lead_id})
    if not lead_doc:
        return {
            "qualified": False,
            "reason": "Lead not found",
            "criteria_results": [],
            "openai_decision": None,
        }
    lead = SimpleNamespace(**lead_doc)

    custom_fields: Dict[str, Any] = {}
    try:
        integ = await db["lead_integrations"].find_one({"lead_id": lead_id}, projection={"custom_fields": 1})
        if integ and integ.get("custom_fields"):
            custom_fields = integ.get("custom_fields") if isinstance(integ.get("custom_fields"), dict) else json.loads(integ.get("custom_fields"))
    except Exception as e:
        logger.debug("Could not load custom fields for lead %s: %s", lead_id, e)

    if custom_fields:
        lead.qualification_answers = _merge_custom_fields_into_qualification_answers(
            getattr(lead, "qualification_answers", None) or {},
            custom_fields,
        )

    # Criteria checklist: valid phone, valid email (then DB criteria e.g. excluded countries)
    system_results = _system_criteria_results(lead)
    # 0 = valid_phone, 1 = valid_email
    if not system_results[0]["passed"]:
        if update_lead:
            await db["leads"].update_one(
                {"id": lead_id},
                {"$set": {"is_qualified_lead": "No", "status": LeadStatus.CONTACTED.value}},
            )
        reason = "Valid phone required: number must include country code (e.g. +91, +1) and at least 10 digits."
        return {
            "qualified": False,
            "reason": reason,
            "criteria_results": system_results,
            "openai_decision": None,
        }
    if not system_results[1]["passed"]:
        if update_lead:
            await db["leads"].update_one(
                {"id": lead_id},
                {"$set": {"is_qualified_lead": "No", "status": LeadStatus.CONTACTED.value}},
            )
        reason = "Valid email required (format and genuine, no placeholder or spam)."
        return {
            "qualified": False,
            "reason": reason,
            "criteria_results": system_results,
            "openai_decision": None,
        }

    # Load active criteria for this lead's admin (personalization: each admin has their own criteria)
    lead_admin_id = getattr(lead, "admin_id", None)
    criteria: List[LeadQualifyingCriterion] = []
    cursor = db["lead_qualifying_criteria"].find({"active": True, "admin_id": lead_admin_id}).sort("sort_order", 1)
    async for row in cursor:
        criteria.append(
            LeadQualifyingCriterion(
                key=row.get("key") or "",
                label=row.get("label") or (row.get("key") or ""),
                options=row.get("options") or [],
                active=bool(row.get("active", True)),
                sort_order=int(row.get("sort_order") or 0),
                rule_type=row.get("rule_type"),
                lead_field=row.get("lead_field"),
            )
        )

    criteria_results: List[Dict] = list(system_results)
    for c in criteria:
        passed, fail_reason, res = _check_criterion(lead, c)
        criteria_results.append(res)
        if not passed:
            # Persist result and return
            if update_lead:
                await db["leads"].update_one(
                    {"id": lead_id},
                    {
                        "$set": {
                            "is_qualified_lead": "No",
                            "status": LeadStatus.CONTACTED.value,
                            "notes": _append_qualification_note(getattr(lead, "notes", None), fail_reason),
                        }
                    },
                )
            return {
                "qualified": False,
                "reason": fail_reason or "Rule check failed",
                "criteria_results": criteria_results,
                "openai_decision": None,
            }

    # All criteria passed -> OpenAI (with criteria context so AI aligns with rule intent)
    summary = _build_lead_summary(lead)
    if custom_fields:
        summary += "\nWebhook custom fields: " + json.dumps(custom_fields)
    criteria_context = _build_criteria_context(criteria, criteria_results[len(system_results):])
    openai_decision = await _openai_qualify(summary, criteria_context=criteria_context)
    if _should_override_openai_spam_rejection(lead, openai_decision):
        logger.info(
            "Overriding OpenAI spam rejection for lead %s due to deterministic real-lead signals",
            lead_id,
        )
        openai_decision = {
            "qualified": True,
            "reason": "Lead information appears valid and relevant.",
        }
    qualified = openai_decision.get("qualified", False)
    reason = openai_decision.get("reason", "")

    if update_lead:
        await db["leads"].update_one(
            {"id": lead_id},
            {
                "$set": {
                    "is_qualified_lead": "Yes" if qualified else "No",
                    "status": LeadStatus.CONTACTED.value,
                    "notes": _append_qualification_note(getattr(lead, "notes", None), reason),
                }
            },
        )

    logger.info(
        "Qualification result for lead %s: qualified=%s reason=%s openai_decision=%s",
        lead_id,
        qualified,
        reason,
        openai_decision,
    )

    return {
        "qualified": qualified,
        "reason": reason,
        "criteria_results": criteria_results,
        "openai_decision": openai_decision,
    }
