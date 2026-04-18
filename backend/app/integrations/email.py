"""Email service for notifications and call notes."""

from typing import Optional, List
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import json

import aiosmtplib

from app.config import settings


class EmailService:
    """Service for sending emails."""

    def __init__(
        self,
        smtp_host: Optional[str] = None,
        smtp_port: Optional[int] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        from_email: Optional[str] = None,
    ):
        self.smtp_host = smtp_host or settings.smtp_host
        self.smtp_port = smtp_port or settings.smtp_port
        self.username = username or settings.smtp_user
        self.password = password or settings.smtp_password
        self.from_email = from_email or settings.from_email

    async def send_email(
        self,
        to: str,
        subject: str,
        body_text: str,
        body_html: Optional[str] = None,
        cc: Optional[List[str]] = None,
    ) -> bool:
        """
        Send an email.
        
        Args:
            to: Recipient email address
            subject: Email subject
            body_text: Plain text body
            body_html: Optional HTML body
            cc: Optional CC recipients
            
        Returns:
            True if sent successfully
        """
        if not all([self.smtp_host, self.username, self.password]):
            print("Email not configured - would send:", subject, "to", to)
            return False
        
        # Create message
        message = MIMEMultipart("alternative")
        message["From"] = self.from_email
        message["To"] = to
        message["Subject"] = subject
        
        if cc:
            message["Cc"] = ", ".join(cc)
        
        # Add text part
        message.attach(MIMEText(body_text, "plain"))
        
        # Add HTML part if provided
        if body_html:
            message.attach(MIMEText(body_html, "html"))
        
        try:
            await aiosmtplib.send(
                message,
                hostname=self.smtp_host,
                port=self.smtp_port,
                username=self.username,
                password=self.password,
                start_tls=True,
            )
            return True
        except Exception as e:
            print(f"Failed to send email: {e}")
            return False

    async def send_call_notes(
        self,
        to: str,
        lead_name: str,
        lead_email: str,
        lead_phone: str,
        summary: dict,
        transcript: Optional[str] = None,
        is_test: bool = False,
    ) -> bool:
        """
        Send call notes email.
        
        Args:
            to: Manager email address
            lead_name: Name of the lead
            lead_email: Email of the lead
            lead_phone: Phone of the lead
            summary: Structured call summary
            transcript: Optional full transcript
            is_test: Whether this is a test lead
            
        Returns:
            True if sent successfully
        """
        test_prefix = "[TEST] " if is_test else ""
        subject = f"{test_prefix}Call Notes: {lead_name}"
        
        # Build text body
        body_parts = [
            f"Call Notes for: {lead_name}",
            f"Email: {lead_email}",
            f"Phone: {lead_phone}",
            "",
            "=" * 50,
            "SUMMARY",
            "=" * 50,
        ]
        
        # Add summary fields
        for key, value in summary.items():
            if value:
                formatted_key = key.replace("_", " ").title()
                body_parts.append(f"{formatted_key}: {value}")
        
        if transcript:
            body_parts.extend([
                "",
                "=" * 50,
                "TRANSCRIPT",
                "=" * 50,
                transcript,
            ])
        
        body_text = "\n".join(body_parts)
        
        # Build HTML body
        summary_rows = "".join([
            f"<tr><td style='padding: 8px; border: 1px solid #ddd;'><strong>{k.replace('_', ' ').title()}</strong></td>"
            f"<td style='padding: 8px; border: 1px solid #ddd;'>{v}</td></tr>"
            for k, v in summary.items() if v
        ])
        
        body_html = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6;">
            <div style="max-width: 600px; margin: 0 auto;">
                <h2 style="color: #333;">{test_prefix}Call Notes</h2>
                
                <div style="background: #f5f5f5; padding: 15px; border-radius: 5px; margin-bottom: 20px;">
                    <p><strong>Lead:</strong> {lead_name}</p>
                    <p><strong>Email:</strong> {lead_email}</p>
                    <p><strong>Phone:</strong> {lead_phone}</p>
                </div>
                
                <h3 style="color: #555;">Summary</h3>
                <table style="width: 100%; border-collapse: collapse; margin-bottom: 20px;">
                    {summary_rows}
                </table>
                
                {"<h3 style='color: #555;'>Transcript</h3><pre style='background: #f5f5f5; padding: 15px; border-radius: 5px; white-space: pre-wrap;'>" + transcript + "</pre>" if transcript else ""}
            </div>
        </body>
        </html>
        """
        
        return await self.send_email(
            to=to,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
        )

    async def send_booking_confirmation(
        self,
        to: str,
        lead_name: str,
        booking_time: str,
        booking_link: str,
    ) -> bool:
        """Send booking confirmation to manager."""
        subject = f"New Appointment Booked: {lead_name}"
        
        body_text = f"""
New appointment booked!

Lead: {lead_name}
Time: {booking_time}
Meeting Link: {booking_link}

Please add this to your calendar.
        """
        
        body_html = f"""
        <html>
        <body style="font-family: Arial, sans-serif;">
            <h2>New Appointment Booked!</h2>
            <p><strong>Lead:</strong> {lead_name}</p>
            <p><strong>Time:</strong> {booking_time}</p>
            <p><a href="{booking_link}" style="color: #007bff;">View Meeting Details</a></p>
        </body>
        </html>
        """
        
        return await self.send_email(
            to=to,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
        )

    async def send_escalation_notification(
        self,
        to: str,
        lead_name: str,
        lead_phone: str,
        reason: str,
        conversation_summary: Optional[str] = None,
    ) -> bool:
        """Send escalation notification to manager."""
        subject = f"🚨 Escalation Needed: {lead_name}"
        summary_block = (
            f"Conversation Summary:\n{conversation_summary}" if conversation_summary else ""
        )
        body_text = f"""
Escalation Required!

Lead: {lead_name}
Phone: {lead_phone}
Reason: {reason}

{summary_block}

Please call the lead or check the conversation.
        """
        
        return await self.send_email(
            to=to,
            subject=subject,
            body_text=body_text,
        )


async def send_call_notes_email(
    lead_name: str,
    lead_email: str,
    lead_phone: str,
    summary: dict,
    transcript: Optional[str] = None,
    is_test: bool = False,
):
    """Helper function to send call notes."""
    if not settings.manager_email:
        print("Manager email not configured")
        return False
    
    service = EmailService()
    return await service.send_call_notes(
        to=settings.manager_email,
        lead_name=lead_name,
        lead_email=lead_email,
        lead_phone=lead_phone,
        summary=summary,
        transcript=transcript,
        is_test=is_test,
    )
