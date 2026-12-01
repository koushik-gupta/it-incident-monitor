"""Streamlit interactive monitoring dashboard for IT incidents and alerts."""

import os
import random
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd
import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(
    page_title="IT Incident & Log Monitoring Console",
    page_icon="🛡️",
    layout="wide",
)


def api_get(path: str, params: Optional[Dict[str, Any]] = None) -> Optional[Any]:
    """Send a GET request to the FastAPI backend with friendly error handling."""
    try:
        response = requests.get(f"{API_BASE_URL}{path}", params=params, timeout=5)
        response.raise_for_status()
        return response.json()
    except requests.RequestException:
        return None


def send_mock_logs(logs: List[str]) -> Dict[str, int]:
    """POST a batch of mock raw log lines to /logs/ingest."""
    sent = 0
    alerts_triggered = 0
    for raw_log in logs:
        try:
            resp = requests.post(
                f"{API_BASE_URL}/logs/ingest",
                json={"raw_log": raw_log},
                timeout=5,
            )
            if resp.status_code == 201:
                sent += 1
                if resp.json().get("alert_triggered"):
                    alerts_triggered += 1
        except requests.RequestException:
            break
    return {"sent": sent, "alerts_triggered": alerts_triggered}


def utc_timestamp_str() -> str:
    """Format current UTC timestamp matching the backend log parser format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


# --- Header & Refresh ---
header_col, refresh_col = st.columns([5, 1])
with header_col:
    st.title("IT Incident & Log Monitoring Console")
with refresh_col:
    st.write("")
    if st.button("Refresh Data", use_container_width=True):
        st.rerun()

# --- Sidebar Controls ---
st.sidebar.header("Filters")
severity_filter = st.sidebar.selectbox(
    "Severity",
    options=["All", "CRITICAL", "ERROR", "WARNING", "INFO"],
    index=0,
)
status_filter = st.sidebar.selectbox(
    "Resolution Status",
    options=["All", "Unresolved Only", "Resolved Only"],
    index=0,
)

st.sidebar.markdown("---")
st.sidebar.header("Demo Simulation Controls")
st.sidebar.caption("Trigger live log ingestion directly from the dashboard.")

if st.sidebar.button("Simulate Normal Traffic (5 Logs)", use_container_width=True):
    normal_samples = [
        ("INFO", "auth-service", "200", "User login succeeded"),
        ("INFO", "payment-gateway", "200", "Transaction authorized"),
        ("INFO", "order-api", "200", "Order #4821 confirmed"),
        ("WARNING", "cache-layer", "CACHE_MISS", "High cache miss ratio detected"),
        ("INFO", "db-cluster", "200", "Read replica heartbeat OK"),
    ]
    ts = utc_timestamp_str()
    mock_logs = [
        f"[{ts}] [{sev}] [{svc}] [{code}] {msg}"
        for sev, svc, code, msg in random.sample(normal_samples, k=5)
    ]
    result = send_mock_logs(mock_logs)
    if result["sent"] > 0:
        st.sidebar.success(f"Ingested {result['sent']} normal logs.")
        st.rerun()
    else:
        st.sidebar.error("Could not reach backend API.")

# Style the crash simulation button in red for quick demo visibility.
st.sidebar.markdown(
    """
    <style>
    div[data-testid="stSidebar"] button[kind="primary"] {
        background-color: #d93025;
        border-color: #d93025;
        color: white;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

if st.sidebar.button(
    "Simulate Critical Server Crash (4 Errors)",
    type="primary",
    use_container_width=True,
):
    ts = utc_timestamp_str()
    crash_logs = [
        f"[{ts}] [CRITICAL] [payment-gateway] [500] Database connection timeout",
        f"[{ts}] [CRITICAL] [payment-gateway] [503] Upstream payment processor unreachable",
        f"[{ts}] [CRITICAL] [payment-gateway] [DB_CONN_ERR] Connection pool exhausted",
        f"[{ts}] [CRITICAL] [payment-gateway] [500] Checkout transaction failed abruptly",
    ]
    result = send_mock_logs(crash_logs)
    if result["sent"] > 0:
        msg = f"Sent {result['sent']} CRITICAL logs."
        if result["alerts_triggered"] > 0:
            msg += f" Triggered {result['alerts_triggered']} alert(s)!"
        st.sidebar.warning(msg)
        st.rerun()
    else:
        st.sidebar.error("Could not reach backend API.")

# --- Check Backend Connectivity ---
health = api_get("/health")
if health is None:
    st.error(
        f"Unable to connect to the FastAPI backend at `{API_BASE_URL}`. "
        "Please start the backend server (`uvicorn backend.main:app --reload`) and click **Refresh Data**."
    )
    st.stop()

# --- Fetch Dashboard Data ---
metrics = api_get("/metrics") or {
    "total_incidents": 0,
    "unresolved_count": 0,
    "critical_count": 0,
    "by_service": {},
    "by_severity": {},
}

query_params: Dict[str, Any] = {"limit": 100}
if severity_filter != "All":
    query_params["severity"] = severity_filter
if status_filter == "Unresolved Only":
    query_params["resolved"] = "false"
elif status_filter == "Resolved Only":
    query_params["resolved"] = "true"

incidents = api_get("/incidents", params=query_params) or []
alerts = api_get("/alerts", params={"limit": 50}) or []

# --- KPI Row ---
kpi1, kpi2, kpi3, kpi4 = st.columns(4)
kpi1.metric("Total Incidents", metrics["total_incidents"])
kpi2.metric("Unresolved Incidents", metrics["unresolved_count"])
kpi3.metric("Critical Alerts", metrics["critical_count"])
kpi4.metric("Active Services Affected", len(metrics["by_service"]))

# --- Charts Row ---
chart_col1, chart_col2 = st.columns(2)

with chart_col1:
    st.subheader("Incidents by Service Name")
    if metrics["by_service"]:
        service_df = pd.DataFrame(
            list(metrics["by_service"].items()),
            columns=["Service", "Count"],
        ).set_index("Service")
        st.bar_chart(service_df)
    else:
        st.info("No incident data available yet.")

with chart_col2:
    st.subheader("Incidents by Severity")
    if metrics["by_severity"]:
        severity_order = ["INFO", "WARNING", "ERROR", "CRITICAL"]
        ordered_counts = {
            level: metrics["by_severity"].get(level, 0) for level in severity_order
        }
        severity_df = pd.DataFrame(
            list(ordered_counts.items()),
            columns=["Severity", "Count"],
        ).set_index("Severity")
        st.bar_chart(severity_df)
    else:
        st.info("No severity data available yet.")

# --- Interactive Incident Table & Resolution ---
st.subheader("Incident Log Table")
if incidents:
    display_df = pd.DataFrame(incidents)[
        ["id", "timestamp", "service_name", "severity", "error_code", "message", "resolved"]
    ]
    st.dataframe(display_df, use_container_width=True, hide_index=True)

    unresolved_items = [item for item in incidents if not item["resolved"]]
    if unresolved_items:
        st.markdown("#### Quick Incident Resolution")
        res_col1, res_col2 = st.columns([3, 1])
        options = {
            f"#{item['id']} | [{item['severity']}] {item['service_name']} - {item['message'][:60]}": item["id"]
            for item in unresolved_items
        }
        with res_col1:
            selected_label = st.selectbox("Select an unresolved incident", list(options.keys()))
        with res_col2:
            st.write("")
            if st.button("Mark Incident Resolved", use_container_width=True):
                incident_id = options[selected_label]
                try:
                    patch_resp = requests.patch(
                        f"{API_BASE_URL}/incidents/{incident_id}/resolve",
                        timeout=5,
                    )
                    if patch_resp.status_code == 200:
                        st.success(f"Incident #{incident_id} marked as resolved.")
                        st.rerun()
                    else:
                        st.error(f"Failed to resolve incident #{incident_id} (HTTP {patch_resp.status_code}).")
                except requests.RequestException:
                    st.error("Connection error while resolving incident.")
    else:
        st.success("All filtered incidents are resolved.")
else:
    st.info("No incidents match the current filters.")

# --- Alert Audit Log ---
with st.expander(f"Alert Audit Log ({len(alerts)} recent alerts)", expanded=False):
    if alerts:
        alerts_df = pd.DataFrame(alerts)[
            ["id", "triggered_at", "service_name", "reason", "delivery_status"]
        ]
        st.dataframe(alerts_df, use_container_width=True, hide_index=True)
    else:
        st.info("No automated alerts have been triggered yet.")
