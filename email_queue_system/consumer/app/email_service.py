from abc import ABC, abstractmethod
import json
import logging
import smtplib
from email.message import EmailMessage
import urllib.request
import urllib.error

from .config import settings

logger = logging.getLogger("email_consumer.email_service")


class EmailProvider(ABC):
    """Abstract Base Class for email delivery providers."""

    @abstractmethod
    def send_email(
        self,
        recipient: str,
        subject: str,
        body: str,
        html_body: str | None = None,
    ) -> dict:
        """Send an email to a single recipient.
        
        Returns a dictionary containing delivery details or provider response.
        Raises an Exception if sending fails.
        """
        pass


class SmtpEmailProvider(EmailProvider):
    """SMTP-based email provider (e.g. Mailpit, Gmail, Postfix, Sendgrid SMTP)."""

    def __init__(self):
        self.host = settings.SMTP_HOST
        self.port = settings.SMTP_PORT
        self.username = settings.SMTP_USERNAME
        self.password = settings.SMTP_PASSWORD
        self.sender = settings.EMAIL_FROM

    def send_email(
        self,
        recipient: str,
        subject: str,
        body: str,
        html_body: str | None = None,
    ) -> dict:
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)

        if html_body:
            message.add_alternative(html_body, subtype="html")

        with smtplib.SMTP(self.host, self.port, timeout=30) as smtp:
            smtp.ehlo()
            # Start TLS if port suggests TLS (e.g., 587) or if server supports it
            if smtp.has_extn("starttls"):
                smtp.starttls()
                smtp.ehlo()

            if self.username and self.password:
                smtp.login(self.username, self.password)

            smtp.send_message(message)

        print(f"[SMTP] Email successfully sent to {recipient}")
        return {"status": "sent", "provider": "smtp", "recipient": recipient}


class ResendEmailProvider(EmailProvider):
    """Resend email provider using Resend API / SDK.
    
    Adheres to the Resend API specification (https://resend.com/docs/api-reference/emails/send-email).
    Supports both the official 'resend' python SDK (if installed) and the native HTTP REST API.
    """

    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or settings.RESEND_API_KEY
        self.sender = settings.EMAIL_FROM

    def send_email(
        self,
        recipient: str,
        subject: str,
        body: str,
        html_body: str | None = None,
    ) -> dict:
        if not self.api_key:
            raise ValueError(
                "Resend API key is not configured. Set RESEND_API_KEY in your environment or .env file."
            )

        payload = {
            "from": self.sender,
            "to": [recipient],
            "subject": subject,
            "text": body,
        }
        if html_body:
            payload["html"] = html_body

        # 1. Try using the official resend package if installed
        try:
            import resend  # type: ignore

            resend.api_key = self.api_key
            response = resend.Emails.send(payload)
            print(f"[Resend SDK] Email sent to {recipient}. ID: {response.get('id')}")
            return {"status": "sent", "provider": "resend", "data": response}
        except ImportError:
            # 2. Fall back to direct Resend REST API via standard library urllib (zero dependencies required)
            logger.info("resend package not installed; falling back to direct Resend REST API")
            req = urllib.request.Request(
                "https://api.resend.com/emails",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                    "User-Agent": "EmailQueueSystem/1.0",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    resp_data = json.loads(resp.read().decode("utf-8"))
                    print(f"[Resend REST API] Email sent to {recipient}. ID: {resp_data.get('id')}")
                    return {"status": "sent", "provider": "resend", "data": resp_data}
            except urllib.error.HTTPError as err:
                error_body = err.read().decode("utf-8", errors="replace")
                raise RuntimeError(
                    f"Resend API returned HTTP {err.code}: {error_body}"
                ) from err


def get_email_provider(provider_name: str | None = None) -> EmailProvider:
    """Factory to instantiate the configured email provider."""
    provider = (provider_name or settings.EMAIL_PROVIDER or "smtp").lower()

    if provider == "resend":
        return ResendEmailProvider()
    elif provider == "smtp":
        return SmtpEmailProvider()
    else:
        raise ValueError(
            f"Unsupported EMAIL_PROVIDER '{provider}'. Available providers: 'smtp', 'resend'."
        )


class EmailService:
    """High-level email service facade consumed by workers.
    
    Delegates to the configured EmailProvider strategy (SMTP, Resend, etc.).
    """

    def __init__(self, provider: EmailProvider | None = None):
        self.provider = provider or get_email_provider()

    def send_email(
        self,
        recipient: str,
        subject: str,
        body: str,
        html_body: str | None = None,
    ) -> dict:
        return self.provider.send_email(
            recipient=recipient,
            subject=subject,
            body=body,
            html_body=html_body,
        )
