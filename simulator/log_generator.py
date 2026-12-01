"""CLI script to simulate realistic server log traffic against the monitoring API."""

import os
import random
import time
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

load_dotenv()

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
INGEST_URL = f"{API_BASE_URL}/logs/ingest"

NORMAL_EVENTS = [
    ("INFO", "auth-service", "200", "User token verified successfully"),
    ("INFO", "payment-gateway", "200", "Payment captured for order"),
    ("INFO", "db-cluster", "200", "Connection pool health check passed"),
    ("INFO", "order-api", "201", "New customer order created"),
    ("WARNING", "auth-service", "429", "Elevated login retry rate from single IP"),
    ("WARNING", "db-cluster", "SLOW_QUERY", "Query execution exceeded 800ms"),
    ("ERROR", "order-api", "502", "Temporary inventory service timeout"),
]

BURST_TEMPLATES = {
    "payment-gateway": [
        ("CRITICAL", "500", "Database connection timeout during checkout"),
        ("CRITICAL", "503", "Payment processor gateway unreachable"),
        ("CRITICAL", "DB_CONN_ERR", "Connection pool exhausted on primary node"),
        ("CRITICAL", "500", "Unhandled exception in transaction handler"),
    ],
    "auth-service": [
        ("CRITICAL", "500", "JWT signing key store unavailable"),
        ("CRITICAL", "503", "Identity provider lookup timed out"),
        ("CRITICAL", "DB_CONN_ERR", "Session database write failed"),
        ("CRITICAL", "500", "Authentication worker crash detected"),
    ],
}


def build_raw_log(severity: str, service_name: str, error_code: str, message: str) -> str:
    """Format a log string matching the backend parser pattern."""
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    return f"[{ts}] [{severity}] [{service_name}] [{error_code}] {message}"


def send_log(raw_log: str) -> None:
    """POST a single raw log line to the backend ingest endpoint."""
    try:
        response = requests.post(INGEST_URL, json={"raw_log": raw_log}, timeout=5)
        if response.status_code == 201:
            data = response.json()
            alert_flag = " | ALERT TRIGGERED!" if data.get("alert_triggered") else ""
            print(f"[SENT] {raw_log}{alert_flag}")
        else:
            print(f"[HTTP {response.status_code}] {response.text}")
    except requests.RequestException as exc:
        print(f"[ERROR] Failed to reach {INGEST_URL}: {exc}")


def run_simulator(interval_seconds: float = 2.0) -> None:
    """Continuously emit logs every few seconds with occasional critical error bursts."""
    print(f"Starting log simulator -> {INGEST_URL} (Press Ctrl+C to stop)")
    try:
        while True:
            # ~20% chance to simulate a critical burst of 3-4 errors on one service.
            if random.random() < 0.20:
                service = random.choice(list(BURST_TEMPLATES.keys()))
                burst_size = random.choice([3, 4])
                print(f"\n--- Simulating CRITICAL burst ({burst_size} errors) on {service} ---")
                for severity, code, message in BURST_TEMPLATES[service][:burst_size]:
                    send_log(build_raw_log(severity, service, code, message))
                    time.sleep(0.3)
                print("--- Burst complete ---\n")
            else:
                severity, service, code, message = random.choice(NORMAL_EVENTS)
                send_log(build_raw_log(severity, service, code, message))

            time.sleep(interval_seconds)
    except KeyboardInterrupt:
        print("\nLog simulator stopped.")


if __name__ == "__main__":
    run_simulator()
