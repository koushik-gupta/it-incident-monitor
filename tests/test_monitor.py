"""Pytest unit and API integration tests using an isolated in-memory SQLite database."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, get_db
from backend.main import app
from backend.parser import LogParseError, parse_log_line

# In-memory SQLite database shared across the test session via StaticPool.
TEST_DATABASE_URL = "sqlite://"
test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


def override_get_db():
    """Yield an isolated test database session."""
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def reset_database(monkeypatch):
    """Recreate fresh tables before each test and disable external webhooks."""
    monkeypatch.setenv("WEBHOOK_URL", "")
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    app.dependency_overrides[get_db] = override_get_db
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    """Return a FastAPI TestClient instance."""
    with TestClient(app) as test_client:
        yield test_client


def current_utc_log_ts() -> str:
    """Return current UTC timestamp formatted for log lines."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def test_parse_valid_log_line():
    """1. Valid regex parsing of a standard log string."""
    raw = "[2026-12-01 14:32:10] [CRITICAL] [payment-gateway] [500] Database connection timeout"
    parsed = parse_log_line(raw)

    assert parsed["severity"] == "CRITICAL"
    assert parsed["service_name"] == "payment-gateway"
    assert parsed["error_code"] == "500"
    assert parsed["message"] == "Database connection timeout"
    assert parsed["timestamp"] == datetime(2026, 12, 1, 14, 32, 10)
    assert parsed["raw_log"] == raw


def test_parse_malformed_log_line(client):
    """2. Graceful handling of malformed log strings in parser and API."""
    with pytest.raises(LogParseError):
        parse_log_line("this is not a valid log format")

    response = client.post("/logs/ingest", json={"raw_log": "corrupted log entry"})
    assert response.status_code == 400
    assert "Malformed log format" in response.json()["detail"]


def test_ingest_log_inserts_into_database(client):
    """3. POST /logs/ingest saves the parsed incident and exposes it via GET /incidents."""
    ts = current_utc_log_ts()
    raw = f"[{ts}] [INFO] [auth-service] [200] User login succeeded"

    ingest_resp = client.post("/logs/ingest", json={"raw_log": raw})
    assert ingest_resp.status_code == 201
    body = ingest_resp.json()
    assert body["alert_triggered"] is False
    assert body["incident"]["service_name"] == "auth-service"
    assert body["incident"]["severity"] == "INFO"
    assert body["incident"]["resolved"] is False

    list_resp = client.get("/incidents")
    assert list_resp.status_code == 200
    incidents = list_resp.json()
    assert len(incidents) == 1
    assert incidents[0]["id"] == body["incident"]["id"]


def test_threshold_breach_triggers_alert_on_third_critical(client):
    """4. Alert triggers on the 3rd CRITICAL error within 60s and respects cooldown."""
    ts = current_utc_log_ts()
    raw = f"[{ts}] [CRITICAL] [payment-gateway] [500] Database connection timeout"

    # 1st and 2nd errors should not trigger an alert.
    r1 = client.post("/logs/ingest", json={"raw_log": raw})
    r2 = client.post("/logs/ingest", json={"raw_log": raw})
    assert r1.status_code == 201 and r1.json()["alert_triggered"] is False
    assert r2.status_code == 201 and r2.json()["alert_triggered"] is False

    # 3rd error breaches threshold -> alert triggered with FALLBACK_LOGGED status.
    r3 = client.post("/logs/ingest", json={"raw_log": raw})
    assert r3.status_code == 201
    assert r3.json()["alert_triggered"] is True
    assert r3.json()["alert_status"] == "FALLBACK_LOGGED"

    # 4th error within 60s should be suppressed by cooldown.
    r4 = client.post("/logs/ingest", json={"raw_log": raw})
    assert r4.status_code == 201
    assert r4.json()["alert_triggered"] is False

    # Verify exactly one alert recorded in alert_history.
    alerts_resp = client.get("/alerts")
    assert alerts_resp.status_code == 200
    alerts = alerts_resp.json()
    assert len(alerts) == 1
    assert alerts[0]["service_name"] == "payment-gateway"
    assert alerts[0]["delivery_status"] == "FALLBACK_LOGGED"


def test_resolve_incident_and_not_found(client):
    """5. PATCH /incidents/{id}/resolve updates status and returns 404 for unknown IDs."""
    ts = current_utc_log_ts()
    raw = f"[{ts}] [ERROR] [db-cluster] [DB_CONN_ERR] Read replica lag high"
    create_resp = client.post("/logs/ingest", json={"raw_log": raw})
    incident_id = create_resp.json()["incident"]["id"]

    resolve_resp = client.patch(f"/incidents/{incident_id}/resolve")
    assert resolve_resp.status_code == 200
    assert resolve_resp.json()["resolved"] is True

    missing_resp = client.patch("/incidents/99999/resolve")
    assert missing_resp.status_code == 404
