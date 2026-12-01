"""Pydantic v2 request and response validation schemas."""

from datetime import datetime
from typing import Dict, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

SeverityLevel = Literal["INFO", "WARNING", "ERROR", "CRITICAL"]


class LogIngestRequest(BaseModel):
    """Accepts either a raw log line or structured log fields."""

    raw_log: Optional[str] = Field(
        default=None,
        description="Raw log string, e.g. '[2026-12-01 14:32:10] [CRITICAL] [payment-gateway] [500] DB timeout'",
    )
    timestamp: Optional[datetime] = None
    service_name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    severity: Optional[SeverityLevel] = None
    error_code: Optional[str] = Field(default=None, max_length=50)
    message: Optional[str] = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_payload_mode(self) -> "LogIngestRequest":
        """Ensure either raw_log OR all required structured fields are supplied."""
        if self.raw_log and self.raw_log.strip():
            return self

        if self.service_name and self.severity and self.message:
            return self

        raise ValueError(
            "Provide either 'raw_log' or all structured fields: 'service_name', 'severity', and 'message'."
        )


class IncidentResponse(BaseModel):
    """Serialized representation of an Incident record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    timestamp: datetime
    service_name: str
    severity: str
    error_code: Optional[str] = None
    message: str
    raw_log: str
    resolved: bool


class LogIngestResponse(BaseModel):
    """Response returned after ingesting a log and evaluating alert rules."""

    incident: IncidentResponse
    alert_triggered: bool
    alert_status: Optional[str] = None


class AlertHistoryResponse(BaseModel):
    """Serialized representation of an AlertHistory record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    triggered_at: datetime
    service_name: str
    reason: str
    delivery_status: str


class MetricsResponse(BaseModel):
    """Aggregated monitoring statistics for the dashboard KPIs and charts."""

    total_incidents: int
    unresolved_count: int
    critical_count: int
    by_service: Dict[str, int]
    by_severity: Dict[str, int]
