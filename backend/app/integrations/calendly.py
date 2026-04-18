"""Calendly integration for appointment scheduling."""

from datetime import date, datetime, timedelta
from typing import Optional, List, Dict, Any

import httpx

from app.config import settings


class CalendlyClient:
    """Client for Calendly API."""

    BASE_URL = "https://api.calendly.com"

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or settings.calendly_api_key
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def get_current_user(self) -> Dict[str, Any]:
        """Get current user info."""
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.BASE_URL}/users/me",
                headers=self.headers,
            )
            response.raise_for_status()
            return response.json()

    async def get_event_types(self) -> List[Dict[str, Any]]:
        """Get available event types."""
        user = await self.get_current_user()
        user_uri = user["resource"]["uri"]
        
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.BASE_URL}/event_types",
                headers=self.headers,
                params={"user": user_uri},
            )
            response.raise_for_status()
            data = response.json()
            
            return [
                {
                    "uri": et["uri"],
                    "name": et["name"],
                    "duration": et["duration"],
                    "slug": et["slug"],
                    "scheduling_url": et["scheduling_url"],
                }
                for et in data.get("collection", [])
            ]

    async def get_availability(
        self,
        event_type_uri: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> List[Dict[str, Any]]:
        """
        Get available time slots for an event type.
        
        Args:
            event_type_uri: URI of the event type
            start_date: Start date for availability check
            end_date: End date for availability check
            
        Returns:
            List of available slots
        """
        # Use configured event type if not specified
        event_type_uri = event_type_uri or settings.calendly_event_type_uri
        
        if not event_type_uri:
            # Get first event type
            event_types = await self.get_event_types()
            if event_types:
                event_type_uri = event_types[0]["uri"]
            else:
                return []
        
        # Set date range
        start_date = start_date or date.today()
        end_date = end_date or (start_date + timedelta(days=7))
        
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.BASE_URL}/event_type_available_times",
                headers=self.headers,
                params={
                    "event_type": event_type_uri,
                    "start_time": f"{start_date}T00:00:00Z",
                    "end_time": f"{end_date}T23:59:59Z",
                },
            )
            response.raise_for_status()
            data = response.json()
            
            return [
                {
                    "start_time": slot["start_time"],
                    "status": slot["status"],
                    "scheduling_url": slot.get("scheduling_url"),
                }
                for slot in data.get("collection", [])
                if slot["status"] == "available"
            ]

    async def create_one_off_event(
        self,
        email: str,
        name: str,
        start_time: str,
        end_time: str,
        event_type_uri: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Create a scheduled event directly via API.
        
        Note: Calendly's API doesn't support direct event creation for
        most accounts. This is a placeholder for the scheduling URL approach.
        """
        # In practice, you would redirect users to the scheduling URL
        # or use Calendly's embed/popup for scheduling
        
        event_type_uri = event_type_uri or settings.calendly_event_type_uri
        
        return {
            "message": "Direct booking not supported via API",
            "scheduling_url": f"https://calendly.com/schedule?event_type={event_type_uri}",
            "suggested_approach": "Use scheduling URL or Calendly embed",
        }


async def get_calendly_availability(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    event_type: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Get Calendly availability."""
    client = CalendlyClient()
    return await client.get_availability(
        event_type_uri=event_type,
        start_date=start_date,
        end_date=end_date,
    )


async def get_calendly_event_types() -> List[Dict[str, Any]]:
    """Get Calendly event types."""
    client = CalendlyClient()
    return await client.get_event_types()


async def create_calendly_booking(
    email: str,
    name: str,
    slot_start: str,
    event_type: Optional[str] = None,
    notes: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Create a Calendly booking.
    
    Note: Calendly doesn't support direct API booking for most accounts.
    This returns the scheduling URL for the user to complete booking.
    """
    client = CalendlyClient()
    
    # Get event type URL
    event_types = await client.get_event_types()
    
    if not event_types:
        return {
            "success": False,
            "message": "No event types available",
        }
    
    # Find matching event type or use first
    event_type_info = event_types[0]
    for et in event_types:
        if event_type and (et["slug"] == event_type or et["uri"] == event_type):
            event_type_info = et
            break
    
    # Return scheduling URL
    scheduling_url = event_type_info.get("scheduling_url", "")
    
    return {
        "success": True,
        "uri": scheduling_url,
        "uuid": None,  # Would be set after actual booking
        "event_type": event_type_info["name"],
        "message": f"Please complete booking at: {scheduling_url}",
    }


async def cancel_calendly_booking(
    booking_id: str,
    reason: Optional[str] = None,
) -> bool:
    """Cancel a Calendly booking."""
    client = CalendlyClient()
    
    async with httpx.AsyncClient() as http_client:
        response = await http_client.post(
            f"{CalendlyClient.BASE_URL}/scheduled_events/{booking_id}/cancellation",
            headers=client.headers,
            json={"reason": reason or "Cancelled by user"},
        )
        return response.status_code == 201
