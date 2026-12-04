"""E-mail notifications for new alerts over SMTP (STARTTLS)."""

import logging
import smtplib
from email.message import EmailMessage

from app.core.config import Settings
from app.models import Alert, Device

logger = logging.getLogger(__name__)


class NotificationService:
    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return bool(self.settings.smtp_host and self.settings.alert_email_to)

    def build_message(self, alert: Alert, device: Device) -> EmailMessage:
        msg = EmailMessage()
        msg["Subject"] = f"[{alert.severity.value.upper()}] {device.name}: {alert.alert_type.value.replace('_', ' ')}"
        msg["From"] = self.settings.alert_email_from
        msg["To"] = ", ".join(self.settings.alert_email_to)
        msg.set_content(
            f"Device:   {device.name} ({device.ip_address})\n"
            f"Type:     {device.device_type.value}\n"
            f"Location: {device.location or '-'}\n"
            f"Alert:    {alert.alert_type.value}\n"
            f"Severity: {alert.severity.value}\n"
            f"Message:  {alert.message}\n"
            f"Incident: {alert.incident_id}\n"
        )
        return msg

    def send_alert_email(self, alert: Alert, device: Device) -> bool:
        """Send one alert e-mail. Returns False (and logs) instead of raising on failure."""
        if not self.enabled:
            logger.info("SMTP not configured; skipping alert e-mail", extra={"alert_id": alert.id})
            return False
        try:
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=10) as smtp:
                smtp.starttls()
                if self.settings.smtp_username:
                    smtp.login(self.settings.smtp_username, self.settings.smtp_password)
                smtp.send_message(self.build_message(alert, device))
        except (smtplib.SMTPException, OSError) as exc:
            logger.error("alert e-mail failed", extra={"alert_id": alert.id, "error": str(exc)})
            return False
        logger.info("alert e-mail sent", extra={"alert_id": alert.id})
        return True
