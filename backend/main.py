"""FastAPI application entry point and REST API endpoints."""

import logging
from contextlib import asynccontextmanager
from typing import List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.alerter import send_alert
from backend.database import Base, engine, get_db
from backend.models import AlertHistory, Incident, utc_now
from backend.parser import ALERT_SEVERITIES, LogParseError, check_alert_threshold, parse_log_line
from backend.schemas import (
    AlertHistoryResponse,
    IncidentResponse,
    LogIngestRequest,
    LogIngestResponse,
    MetricsResponse,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create database tables on application startup."""
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="Automated IT Incident & Log Monitoring API",
    description="Ingests server logs, detects incident bursts, and triggers automated alerts.",
    version="1.0.0",
    lifespan=lifespan,
)

# Allow Streamlit (and local tools) to call the API cleanly.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    """Simple health check endpoint for monitoring and readiness checks."""
    return {"status": "healthy"}


@app.post("/logs/ingest", response_model=LogIngestResponse, status_code=201)
def ingest_log(payload: LogIngestRequest, db: Session = Depends(get_db)):
    """Parse an incoming log, store it as an Incident, and evaluate alert rules."""
    if payload.raw_log:
        try:
            parsed = parse_log_line(payload.raw_log)
        except LogParseError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    else:
        ts = payload.timestamp.replace(tzinfo=None) if payload.timestamp else utc_now()
        code_part = f" [{payload.error_code}]" if payload.error_code else ""
        synthetic_raw = (
            f"[{ts.strftime('%Y-%m-%d %H:%M:%S')}] [{payload.severity}] "
            f"[{payload.service_name}]{code_part} {payload.message}"
        )
        parsed = {
            "timestamp": ts,
            "severity": payload.severity,
            "service_name": payload.service_name,
            "error_code": payload.error_code,
            "message": payload.message,
            "raw_log": synthetic_raw,
        }

    incident = Incident(
        timestamp=parsed["timestamp"],
        service_name=parsed["service_name"],
        severity=parsed["severity"],
        error_code=parsed["error_code"],
        message=parsed["message"],
        raw_log=parsed["raw_log"],
        resolved=False,
    )
    db.add(incident)
    db.commit()
    db.refresh(incident)

    # Evaluate sliding-window alert rule for ERROR / CRITICAL events.
    alert_triggered = False
    alert_status = None
    if incident.severity in ALERT_SEVERITIES:
        reason = check_alert_threshold(db, incident.service_name)
        if reason:
            alert_record = send_alert(db, incident.service_name, reason)
            alert_triggered = True
            alert_status = alert_record.delivery_status

    return LogIngestResponse(
        incident=IncidentResponse.model_validate(incident),
        alert_triggered=alert_triggered,
        alert_status=alert_status,
    )


@app.get("/incidents", response_model=List[IncidentResponse])
def list_incidents(
    severity: Optional[str] = Query(default=None),
    service_name: Optional[str] = Query(default=None),
    resolved: Optional[bool] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Return stored incidents ordered newest first with optional filters."""
    query = db.query(Incident)

    if severity:
        query = query.filter(Incident.severity == severity.upper())
    if service_name:
        query = query.filter(Incident.service_name == service_name)
    if resolved is not None:
        query = query.filter(Incident.resolved == resolved)

    return (
        query.order_by(Incident.timestamp.desc(), Incident.id.desc())
        .limit(limit)
        .all()
    )


@app.get("/metrics", response_model=MetricsResponse)
def get_metrics(db: Session = Depends(get_db)):
    """Return aggregated incident counts for dashboard KPIs and charts."""
    total_incidents = db.query(func.count(Incident.id)).scalar() or 0
    unresolved_count = (
        db.query(func.count(Incident.id)).filter(Incident.resolved.is_(False)).scalar() or 0
    )
    critical_count = (
        db.query(func.count(Incident.id)).filter(Incident.severity == "CRITICAL").scalar() or 0
    )

    service_rows = (
        db.query(Incident.service_name, func.count(Incident.id))
        .group_by(Incident.service_name)
        .all()
    )
    severity_rows = (
        db.query(Incident.severity, func.count(Incident.id))
        .group_by(Incident.severity)
        .all()
    )

    return MetricsResponse(
        total_incidents=total_incidents,
        unresolved_count=unresolved_count,
        critical_count=critical_count,
        by_service={name: count for name, count in service_rows},
        by_severity={level: count for level, count in severity_rows},
    )


@app.patch("/incidents/{incident_id}/resolve", response_model=IncidentResponse)
def resolve_incident(incident_id: int, db: Session = Depends(get_db)):
    """Mark a specific incident as resolved."""
    incident = db.query(Incident).filter(Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found.")

    incident.resolved = True
    db.commit()
    db.refresh(incident)
    return incident


@app.get("/alerts", response_model=List[AlertHistoryResponse])
def list_alerts(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Return recent triggered alerts ordered newest first."""
    return (
        db.query(AlertHistory)
        .order_by(AlertHistory.triggered_at.desc(), AlertHistory.id.desc())
        .limit(limit)
        .all()
    )
