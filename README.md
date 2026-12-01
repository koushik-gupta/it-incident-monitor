# Automated IT Incident & Log Monitoring Tool

A lightweight, full-stack log monitoring and automated alerting system built with **Python**, **FastAPI**, **SQLAlchemy (SQLite)**, **Streamlit**, and **Pytest**. It ingests server logs in real time, parses structured incident fields, detects critical error bursts using a 60-second sliding window, and triggers Slack/Discord alerts (with automatic fallback logging).

## Architecture Overview

```text
+-----------------------+        HTTP POST /logs/ingest        +------------------------------+
|  Log Traffic Simulator| -----------------------------------> |        FastAPI Backend       |
| (simulator/           |                                      |  (backend/main.py)           |
|  log_generator.py)    |                                      |                              |
+-----------------------+                                      |  1. Regex Parser (parser.py) |
                                                               |  2. Threshold Engine (60s)   |
+-----------------------+      REST API (GET/POST/PATCH)       |  3. Webhook Alerter          |
|  Streamlit Dashboard  | <----------------------------------> |     (alerter.py)             |
| (frontend/            |                                      +--------------+---------------+
|  dashboard.py)        |                                                     |
+-----------------------+                                                     | SQLAlchemy ORM
                                                                              v
                                                               +------------------------------+
                                                               |     SQLite (incidents.db)    |
                                                               |  - incidents                 |
                                                               |  - alert_history             |
                                                               +--------------+---------------+
                                                                              |
                                                                              | HTTP POST (Optional)
                                                                              v
                                                               +------------------------------+
                                                               |  Slack / Discord Webhook     |
                                                               |  (or Local Fallback Logger)  |
                                                               +------------------------------+
```

## Key Features

- **Log Ingestion & Parsing:** Accepts either raw server log lines (`[YYYY-MM-DD HH:MM:SS] [SEVERITY] [service] [code] message`) or structured JSON payloads, handling malformed inputs cleanly.
- **Sliding-Window Alert Engine:** Automatically triggers an alert when a service records **3 or more `ERROR`/`CRITICAL` incidents within 60 seconds**, with built-in 60-second cooldown to prevent duplicate alert spam.
- **Webhook Notifications with Fallback:** Auto-detects Slack vs. Discord webhook URLs from `.env` and gracefully logs a warning + records `FALLBACK_LOGGED` in `alert_history` if no webhook is configured.
- **Interactive Monitoring Console:** Streamlit dashboard with live KPI cards, service/severity bar charts, severity & resolution filters, one-click incident resolution, an Alert Audit Log, and built-in **Demo Simulation Controls**.
- **Automated Tests:** Pytest unit and integration suite using an isolated in-memory SQLite database.

## Project Structure

```text
it-incident-monitor/
├── backend/
│   ├── __init__.py
│   ├── main.py              # FastAPI app, lifespan events, and REST API endpoints
│   ├── database.py          # SQLAlchemy engine, SessionLocal, and Base setup
│   ├── models.py            # SQLAlchemy ORM models (Incident, AlertHistory)
│   ├── schemas.py           # Pydantic v2 request/response validation schemas
│   ├── parser.py            # Regex log parser and sliding-window threshold detector
│   └── alerter.py           # Slack/Discord webhook notifier with fallback logging
├── frontend/
│   └── dashboard.py         # Streamlit interactive monitoring dashboard
├── simulator/
│   └── log_generator.py     # CLI script to simulate realistic server log traffic
├── tests/
│   ├── __init__.py
│   └── test_monitor.py      # Pytest unit & API integration tests
├── .env.example             # Environment variable template
├── .gitignore               # Standard Python/SQLite/env gitignore
├── requirements.txt         # Pinned Python dependencies
└── README.md                # Setup guide, architecture, and API docs
```

## Local Setup Instructions

### 1. Create a Virtual Environment & Install Dependencies

```bash
cd it-incident-monitor
python -m venv venv

# On Windows:
venv\Scripts\activate
# On macOS / Linux:
source venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

The default values work out of the box with local SQLite and fallback logging.

### 3. Run the Application (Two Terminals)

**Terminal 1 — Start the FastAPI Backend:**

```bash
uvicorn backend.main:app --reload --port 8000
```

Interactive Swagger API docs will be available at `http://127.0.0.1:8000/docs`.

**Terminal 2 — Start the Streamlit Dashboard:**

```bash
streamlit run frontend/dashboard.py
```

The dashboard will open at `http://localhost:8501`.

### 4. (Optional) Run the Continuous Log Traffic Simulator

In a third terminal, simulate continuous background logs and occasional critical bursts:

```bash
python simulator/log_generator.py
```

> **Tip for live demos:** You can also trigger normal traffic or a 4-error critical crash directly from the **Demo Simulation Controls** in the Streamlit sidebar.

## Slack / Discord Webhook Configuration

1. Create an Incoming Webhook URL in your **Slack** workspace or **Discord** server channel settings.
2. Add it to your `.env` file:
   ```env
   WEBHOOK_URL=https://hooks.slack.com/services/YOUR/WEBHOOK/URL
   ```
   *(Or paste a `https://discord.com/api/webhooks/...` URL — the alerter automatically detects Discord vs. Slack payload format.)*
3. Restart the FastAPI server so the updated environment variable is loaded.

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Health check (`{"status": "healthy"}`) |
| `POST` | `/logs/ingest` | Ingest a raw log string or structured fields and evaluate alert rules |
| `GET` | `/incidents` | List incidents (optional filters: `severity`, `service_name`, `resolved`, `limit`) |
| `GET` | `/metrics` | Aggregated counts (total, unresolved, critical, by service, by severity) |
| `PATCH` | `/incidents/{incident_id}/resolve` | Mark an incident as resolved (`404` if not found) |
| `GET` | `/alerts` | List recent triggered alerts from `alert_history` |

## Running Tests

Run the Pytest suite from the project root:

```bash
pytest -v
```
