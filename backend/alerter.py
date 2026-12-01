"""Slack and Discord webhook notifier with fallback logging."""

import logging
import os
from typing import Dict

import requests
from dotenv import load_dotenv
from sqlalchemy.orm import Session

from backend.models import AlertHistory, utc_now

load_dotenv()

logger = logging.getLogger("incident_monitor.alerter")


def build_webhook_payload(webhook_url: str, service_name: str, reason: str) -> Dict[str, str]:
    """Build a JSON payload compatible with Discord or Slack based on the webhook URL."""
    alert_text = f"[ALERT] Service: {service_name} | {reason}"
    if "discord.com" in webhook_url.lower():
        return {"content": alert_text}
    return {"text": alert_text}


def send_alert(db: Session, service_name: str, reason: str) -> AlertHistory:
    """Deliver an alert via webhook if configured, otherwise log a fallback warning.

    Always records the outcome in the alert_history table.
    """
    webhook_url = os.getenv("WEBHOOK_URL", "").strip()
    delivery_status = "FALLBACK_LOGGED"

    if webhook_url:
        payload = build_webhook_payload(webhook_url, service_name, reason)
        try:
            response = requests.post(webhook_url, json=payload, timeout=5)
            if 200 <= response.status_code < 300:
                delivery_status = "SENT"
                logger.info("Webhook alert sent for %s (HTTP %s).", service_name, response.status_code)
            else:
                logger.warning(
                    "Webhook returned HTTP %s for %s. Falling back to local log. Reason: %s",
                    response.status_code,
                    service_name,
                    reason,
                )
                delivery_status = "FALLBACK_LOGGED"
        except requests.RequestException as exc:
            logger.warning(
                "Webhook delivery failed for %s (%s). Falling back to local log. Reason: %s",
                service_name,
                exc,
                reason,
            )
            delivery_status = "FALLBACK_LOGGED"
    else:
        logger.warning(
            "WEBHOOK_URL not configured — [FALLBACK ALERT] Service='%s' | %s",
            service_name,
            reason,
        )

    alert_record = AlertHistory(
        triggered_at=utc_now(),
        service_name=service_name,
        reason=reason,
        delivery_status=delivery_status,
    )
    db.add(alert_record)
    db.commit()
    db.refresh(alert_record)
    return alert_record
