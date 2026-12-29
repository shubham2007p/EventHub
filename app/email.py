import logging
import os
import httpx

logger = logging.getLogger(__name__)

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"




def send_ticket_email(
    to_email: str,
    guest_name: str,
    event_name: str,
    starts_at: str,
    venue: str,
    ticket_token: str,
) -> None:
    """Send confirmation email with event details and QR ticket link via Brevo."""
    api_key = os.getenv("BREVO_API_KEY", "").strip()
    sender_email = os.getenv("BREVO_SENDER_EMAIL", "").strip()
    base_url = os.getenv("PUBLIC_BASE_URL", "https://onrender.com").rstrip("/")


    if not api_key or not sender_email:
        logger.warning("Brevo credentials missing; skipping ticket email to %s", to_email)
        return

    qr_url = f"{base_url}/tickets/{ticket_token}/qr"

    payload = {
        "sender": {"name": "EventHub", "email": sender_email},
        "to": [{"email": to_email, "name": guest_name}],
        "subject": f"Your Ticket for {event_name}",
        "htmlContent": f"""
            <h2>You're registered for {event_name}!</h2>
            <p>Hi {guest_name},</p>
            <p><strong>Venue:</strong> {venue}<br />
            <strong>Starts At:</strong> {starts_at}</p>
            <p>Show this QR code at the door for entry:</p>
            <p><img src="{qr_url}" alt="Ticket QR Code" width="220" height="220" /></p>
            <p>Or open your ticket directly: <a href="{qr_url}">{qr_url}</a></p>
            <p><small>Ticket Token: <code>{ticket_token}</code></small></p>
        """,
    }

    try:
        response = httpx.post(
            BREVO_API_URL,
            headers={
                "accept": "application/json",
                "content-type": "application/json",
                "api-key": api_key,
            },
            json=payload,
            timeout=5.0,
        )
        response.raise_for_status()
        logger.info("Ticket email sent to %s for event %s", to_email, event_name)
    except Exception:
        # Never crash registration or roll back the seat if email fails/times out
        logger.exception("Failed to send ticket email to %s", to_email)
