"""
Phone number normalization for outbound calls.

Twilio Verified Caller IDs and Bolna/Twilio APIs expect E.164 format (+ followed by digits only).
Stored lead numbers may have spaces, dashes, or missing + (e.g. "91 99 1234 5855"). Normalizing
before sending ensures they match the verified number in Twilio.
"""

import re


def normalize_phone_e164(phone: str) -> str:
    """
    Normalize a phone string to E.164-like form: + followed by digits only.
    So Twilio/Bolna receive the same format as in Verified Caller IDs (e.g. +919912345855).
    """
    if not phone or not isinstance(phone, str):
        return (phone or "").strip()
    s = phone.strip()
    digits = re.sub(r"\D", "", s)
    if not digits:
        return s
    return "+" + digits
