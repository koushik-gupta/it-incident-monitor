"""SQLAlchemy ORM models for incidents and alert history."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Integer, String

from backend.database import Base


def utc_now() -> datetime:
    """Return current UTC time as a naive datetime for consistent SQLite comparisons."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Incident(Base):
    """Represents a single parsed server log event or incident."""

    __tablename__ = "incidents"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=utc_now, nullable=False, index=True)
    service_name = Column(String(100), nullable=False, index=True)
    severity = Column(String(20), nullable=False, index=True)
    error_code = Column(String(50), nullable=True)
    message = Column(String(500), nullable=False)
    raw_log = Column(String(1000), nullable=False)
    resolved = Column(Boolean, default=False, nullable=False, index=True)


class AlertHistory(Base):
    """Audit log of automated alerts triggered by threshold breaches."""

    __tablename__ = "alert_history"

    id = Column(Integer, primary_key=True, index=True)
    triggered_at = Column(DateTime, default=utc_now, nullable=False, index=True)
    service_name = Column(String(100), nullable=False, index=True)
    reason = Column(String(500), nullable=False)
    delivery_status = Column(String(30), nullable=False)