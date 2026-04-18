"""Twilio telephony provider implementation."""

from typing import Optional, Dict, Any

from twilio.rest import Client
from twilio.base.exceptions import TwilioRestException

from app.telephony.base import TelephonyProvider, CallResult
from app.config import settings


class TwilioProvider(TelephonyProvider):
    """Twilio implementation of telephony provider."""

    def __init__(
        self,
        account_sid: Optional[str] = None,
        auth_token: Optional[str] = None,
        phone_number: Optional[str] = None,
    ):
        self.account_sid = account_sid or settings.twilio_account_sid
        self.auth_token = auth_token or settings.twilio_auth_token
        self.phone_number = phone_number or settings.twilio_phone_number
        
        if self.account_sid and self.auth_token:
            self.client = Client(self.account_sid, self.auth_token)
        else:
            self.client = None

    def _check_client(self):
        """Ensure client is configured."""
        if not self.client:
            raise ValueError("Twilio client not configured. Set TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN.")

    async def start_outbound_call(
        self,
        to_number: str,
        from_number: Optional[str] = None,
        webhook_url: Optional[str] = None,
        twiml: Optional[str] = None,
        status_callback: Optional[str] = None,
        record: bool = True,
        recording_status_callback: Optional[str] = None,
        **kwargs,
    ) -> CallResult:
        """
        Initiate an outbound call via Twilio.
        
        Args:
            to_number: Destination phone number (E.164 format)
            from_number: Caller ID (defaults to configured number)
            webhook_url: URL for TwiML instructions
            twiml: Inline TwiML (if not using webhook)
            status_callback: URL for status updates
            record: Whether to record the call (default True)
            recording_status_callback: URL Twilio calls when recording is ready
            
        Returns:
            CallResult with call SID
        """
        self._check_client()
        
        try:
            call_params = {
                "to": to_number,
                "from_": from_number or self.phone_number,
            }
            
            if twiml:
                call_params["twiml"] = twiml
            elif webhook_url:
                call_params["url"] = webhook_url
            else:
                # Default TwiML for AI voice
                call_params["twiml"] = """
                    <Response>
                        <Say>Hello! This is an AI assistant calling from the software consulting team. 
                        I'd like to learn more about your project requirements.</Say>
                        <Pause length="1"/>
                        <Connect>
                            <Stream url="wss://your-server.com/voice/stream" />
                        </Connect>
                    </Response>
                """
            
            if status_callback:
                call_params["status_callback"] = status_callback
                call_params["status_callback_event"] = ["initiated", "ringing", "answered", "completed"]
            
            if record:
                call_params["record"] = True
            if recording_status_callback:
                call_params["recording_status_callback"] = recording_status_callback
            
            call = self.client.calls.create(**call_params)

            # SDK version difference: some expose "from" as from_, others as from_formatted
            from_val = getattr(call, "from_", None) or getattr(call, "from_formatted", None)

            return CallResult(
                success=True,
                call_sid=call.sid,
                status=call.status,
                metadata={
                    "to": getattr(call, "to", None),
                    "from": from_val,
                    "direction": getattr(call, "direction", None),
                },
            )
            
        except TwilioRestException as e:
            err_msg = str(e)
            if "trial" in err_msg.lower() or "verified" in err_msg.lower() or "permission" in err_msg.lower():
                import logging
                logging.getLogger(__name__).warning(
                    "Twilio error (trial/verification?): %s — On Trial accounts you must verify the destination number in Twilio Console (Phone Numbers → Manage → Verified Caller IDs).",
                    err_msg,
                )
            return CallResult(
                success=False,
                error=err_msg,
            )

    async def get_call_status(self, call_sid: str) -> CallResult:
        """Get the status of a Twilio call."""
        self._check_client()
        
        try:
            call = self.client.calls(call_sid).fetch()
            
            return CallResult(
                success=True,
                call_sid=call.sid,
                status=call.status,
                metadata={
                    "duration": call.duration,
                    "answered_by": call.answered_by,
                    "end_time": str(call.end_time) if call.end_time else None,
                },
            )
            
        except TwilioRestException as e:
            return CallResult(
                success=False,
                call_sid=call_sid,
                error=str(e),
            )

    async def end_call(self, call_sid: str) -> CallResult:
        """End a Twilio call."""
        self._check_client()
        
        try:
            call = self.client.calls(call_sid).update(status="completed")
            
            return CallResult(
                success=True,
                call_sid=call.sid,
                status=call.status,
            )
            
        except TwilioRestException as e:
            return CallResult(
                success=False,
                call_sid=call_sid,
                error=str(e),
            )

    async def create_conference(
        self,
        name: str,
        **kwargs,
    ) -> CallResult:
        """
        Create a Twilio conference.
        
        Note: Twilio conferences are created implicitly when the first
        participant joins. This returns the expected conference name.
        """
        return CallResult(
            success=True,
            metadata={
                "conference_name": name,
                "note": "Conference will be created when first participant joins",
            },
        )

    async def add_to_conference(
        self,
        conference_name: str,
        call_sid: str,
        **kwargs,
    ) -> CallResult:
        """
        Add an existing call to a conference.
        
        This updates the call with TwiML to join the conference.
        """
        self._check_client()
        
        try:
            twiml = f"""
                <Response>
                    <Dial>
                        <Conference>{conference_name}</Conference>
                    </Dial>
                </Response>
            """
            
            call = self.client.calls(call_sid).update(twiml=twiml)
            
            return CallResult(
                success=True,
                call_sid=call.sid,
                status=call.status,
                metadata={"conference_name": conference_name},
            )
            
        except TwilioRestException as e:
            return CallResult(
                success=False,
                call_sid=call_sid,
                error=str(e),
            )

    async def dial_into_conference(
        self,
        conference_name: str,
        to_number: str,
        from_number: Optional[str] = None,
        whisper_message: Optional[str] = None,
        **kwargs,
    ) -> CallResult:
        """
        Dial a number and add them to a conference.
        
        Args:
            conference_name: Name of the conference
            to_number: Number to dial
            from_number: Caller ID
            whisper_message: Message to play to the person before joining
        """
        self._check_client()
        
        try:
            # Build TwiML
            twiml_parts = ["<Response>"]
            
            if whisper_message:
                twiml_parts.append(f"<Say>{whisper_message}</Say>")
                twiml_parts.append("<Pause length=\"1\"/>")
            
            twiml_parts.append(f"<Dial><Conference>{conference_name}</Conference></Dial>")
            twiml_parts.append("</Response>")
            
            twiml = "".join(twiml_parts)
            
            call = self.client.calls.create(
                to=to_number,
                from_=from_number or self.phone_number,
                twiml=twiml,
            )
            
            return CallResult(
                success=True,
                call_sid=call.sid,
                status=call.status,
                metadata={
                    "conference_name": conference_name,
                    "to": to_number,
                },
            )
            
        except TwilioRestException as e:
            return CallResult(
                success=False,
                error=str(e),
            )

    async def send_sms(
        self,
        to_number: str,
        message: str,
        from_number: Optional[str] = None,
    ) -> CallResult:
        """Send an SMS message."""
        self._check_client()
        
        try:
            sms = self.client.messages.create(
                to=to_number,
                from_=from_number or self.phone_number,
                body=message,
            )
            
            return CallResult(
                success=True,
                call_sid=sms.sid,
                status=sms.status,
            )
            
        except TwilioRestException as e:
            return CallResult(
                success=False,
                error=str(e),
            )
