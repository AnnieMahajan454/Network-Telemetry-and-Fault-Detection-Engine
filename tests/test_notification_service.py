import smtplib

import pytest

from app.core.config import Settings
from app.models import Alert, Device
from app.models.enums import AlertType, DeviceType, Severity
from app.services.notification_service import NotificationService


@pytest.fixture
def alert_and_device():
    device = Device(name="core-rtr", ip_address="10.0.0.1", device_type=DeviceType.ROUTER, location="DC-1")
    alert = Alert(
        id="a1", alert_type=AlertType.DEVICE_OFFLINE, severity=Severity.CRITICAL, message="down", incident_id="i1"
    )
    return alert, device


def _settings(**kw) -> Settings:
    base = {"smtp_host": "smtp.test", "alert_email_to": ["oncall@example.com"], "smtp_username": "u"}
    return Settings(**{**base, **kw})


def test_skips_when_smtp_not_configured(alert_and_device, mocker):
    smtp = mocker.patch("app.services.notification_service.smtplib.SMTP")
    assert NotificationService(_settings(smtp_host="")).send_alert_email(*alert_and_device) is False
    smtp.assert_not_called()


def test_message_content(alert_and_device):
    msg = NotificationService(_settings()).build_message(*alert_and_device)
    assert msg["Subject"] == "[CRITICAL] core-rtr: device offline"
    assert msg["To"] == "oncall@example.com"
    assert "10.0.0.1" in msg.get_content()


def test_sends_with_starttls_and_login(alert_and_device, mocker):
    smtp_cls = mocker.patch("app.services.notification_service.smtplib.SMTP")
    smtp = smtp_cls.return_value.__enter__.return_value
    assert NotificationService(_settings(smtp_password="p")).send_alert_email(*alert_and_device) is True
    smtp.starttls.assert_called_once()
    smtp.login.assert_called_once_with("u", "p")
    smtp.send_message.assert_called_once()


def test_no_login_without_username(alert_and_device, mocker):
    smtp = mocker.patch("app.services.notification_service.smtplib.SMTP").return_value.__enter__.return_value
    NotificationService(_settings(smtp_username="")).send_alert_email(*alert_and_device)
    smtp.login.assert_not_called()


def test_smtp_failure_returns_false(alert_and_device, mocker):
    mocker.patch(
        "app.services.notification_service.smtplib.SMTP", side_effect=smtplib.SMTPConnectError(421, "unavailable")
    )
    assert NotificationService(_settings()).send_alert_email(*alert_and_device) is False
