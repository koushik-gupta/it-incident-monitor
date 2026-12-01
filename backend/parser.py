"""Regex log parser and sliding-window threshold detector."""

import re
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from backend.models import AlertHistory, Incident, utc_now

VALID_SEVERITIES = {"INFO", "WARNING", "ERROR", "CRITICAL"}
ALERT_SEVERITIES = {"ERROR", "CRITICAL"}

# Matches: [YYYY-MM-DD HH:MM:SS] [SEVERITY] [service-name] [optional_error_code] message
LOG_PATTERN = re.compile(
    r"^\[(?P<timestamp>\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\]\s+"
    r"\[(?P<severity>[A-Z]+)\]\s+"
    r"\[(?P<service_name>[^\]]+)\]\s+"
    r"(?:\[(?P<error_code>[^\]]*)\]\s+)?"
    r"(?P<message>.+)$"
)


class LogParseError(ValueError):
    """Raised when a raw log line does not match the expected format."""


def parse_log_line(raw_log: str) -> Dict[str, Any]:
    """Parse a raw log string into structured fields.

    Expected format:
        [2026-12-01 14:32:10] [CRITICAL] [payment-gateway] [500] Database connection timeout
    """
    if not raw_log or not raw_log.strip():
        raise LogParseError("Log line cannot be empty.")

    cleaned = raw_log.strip()
    match = LOG_PATTERN.match(cleaned)
    if not match:
        raise LogParseError(
            "Malformed log format. Expected: "
            "'[YYYY-MM-DD HH:MM:SS] [SEVERITY] [service-name] [error-code] message'"
        )

    data = match.groupdict()

    # Validate timestamp
    try:
        parsed_ts = datetime.strptime(data["timestamp"], "%Y-%m-%d %H:%M:%S")
    except ValueError as exc:
        raise LogParseError(f"Invalid timestamp '{data['timestamp']}': {exc}") from exc

    # Validate severity level
    severity = data["severity"].upper()
    if severity not in VALID_SEVERITIES:
        raise LogParseError(
            f"Unsupported severity '{severity}'. Must be one of: {', '.join(sorted(VALID_SEVERITIES))}."
        )

    # Normalize optional error_code (treat empty or '-' as None)
    raw_code = (data.get("error_code") or "").strip()
    error_code = None if raw_code in ("", "-", "NONE", "N/A") else raw_code

    return {
        "timestamp": parsed_ts,
        "severity": severity,
        "service_name": data["service_name"].strip(),
        "error_code": error_code,
        "message": data["message"].strip(),
        "raw_log": cleaned,
    }


def check_alert_threshold(
    db: Session,
    service_name: str,
    window_seconds: int = 60,
    threshold: int = 3,
) -> Optional[str]:
    """Check whether ERROR/CRITICAL incidents for a service breached the sliding-window threshold.

    Returns an alert reason string if triggered, or None if below threshold or within cooldown.
    """
    now = utc_now()
    window_start = now - timedelta(seconds=window_seconds)

    # Cooldown check: avoid sending duplicate alerts for the same burst within 60 seconds.
    recent_alert = (
        db.query(AlertHistory)
        .filter(
            AlertHistory.service_name == service_name,
            AlertHistory.triggered_at >= window_start,
        )
        .first()
    )
    if recent_alert:
        return None

    # Count ERROR and CRITICAL incidents for this service in the sliding window.
    error_count = (
        db.query(Incident)
        .filter(
            Incident.service_name == service_name,
            Incident.severity.in_(ALERT_SEVERITIES),
            Incident.timestamp >= window_start,
        )
        .count()
    )

    if error_count >= threshold:
        return (
            f"Threshold breached: {error_count} ERROR/CRITICAL incidents for "
            f"'{service_name}' within the last {window_seconds} seconds."
        )

    return None
