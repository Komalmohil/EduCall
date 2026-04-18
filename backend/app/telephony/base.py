"""Base telephony provider interface."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional, Dict, Any


@dataclass
class CallResult:
    """Result of a call operation."""
    success: bool
    call_sid: Optional[str] = None
    status: Optional[str] = None
    error: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class TelephonyProvider(ABC):
    """Abstract base class for telephony providers."""

    @abstractmethod
    async def start_outbound_call(
        self,
        to_number: str,
        from_number: str,
        webhook_url: str,
        **kwargs,
    ) -> CallResult:
        """
        Initiate an outbound call.
        
        Args:
            to_number: Destination phone number
            from_number: Caller ID
            webhook_url: URL for call events
            
        Returns:
            CallResult with call details
        """
        pass

    @abstractmethod
    async def get_call_status(self, call_sid: str) -> CallResult:
        """Get the status of a call."""
        pass

    @abstractmethod
    async def end_call(self, call_sid: str) -> CallResult:
        """End an active call."""
        pass

    @abstractmethod
    async def create_conference(
        self,
        name: str,
        **kwargs,
    ) -> CallResult:
        """Create a conference call."""
        pass

    @abstractmethod
    async def add_to_conference(
        self,
        conference_sid: str,
        call_sid: str,
        **kwargs,
    ) -> CallResult:
        """Add a call to a conference."""
        pass

    @abstractmethod
    async def dial_into_conference(
        self,
        conference_sid: str,
        to_number: str,
        from_number: str,
        **kwargs,
    ) -> CallResult:
        """Dial a number and add them to a conference."""
        pass
