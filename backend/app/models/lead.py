"""Lead data model."""

import enum


class LeadStatus(str, enum.Enum):
    """Lead status enum."""
    NEW = "new"
    CONTACTED = "contacted"
    QUALIFIED = "qualified"  # Legacy: no longer set; use is_qualified_lead + pipeline statuses
    BOOKED = "booked"
    CONVERTED = "converted"
    LOST = "lost"
    QUEUED = "queued"   # Scheduled for outbound call (waiting in queue)
    WAITING = "waiting" # Call not answered; waiting for retry
    CALLING = "calling" # Call placed, ringing / in progress
