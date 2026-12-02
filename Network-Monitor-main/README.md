# Network Monitoring & Incident Detection Platform

A distributed backend platform for monitoring network devices and servers:
telemetry collection, automated failure detection, alerting, and incident
management — exposed through a versioned REST API and WebSockets.

[![CI](https://img.shields.io/badge/CI-GitHub_Actions-blue)](.github/workflows/ci.yml)
[![Coverage](https://img.shields.io/badge/coverage-95%25-brightgreen)](#testing)
[![Python](https://img.shields.io/badge/python-3.12-blue)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688)](https://fastapi.tiangolo.com/)

> **Status note:** this is a from-scratch reference implementation, not a
> battle-tested production system. The [Known Limitations](#known-limitations--honest-scope-notes)
> section at the bottom is deliberately explicit about what's simplified.
> All numbers above (75 tests, 95% coverage, lint/format clean) were
> verified by actually running `pytest`, `ruff`, and `black` against this
> codebase — not estimated.

---

## Table of Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [Data Model (ER Diagram)](#data-model-er-diagram)
- [Alert Lifecycle (Sequence Diagram)](#alert-lifecycle-sequence-diagram)
- [Folder Structure](#folder-structure)
- [Installation](#installation)
- [Configuration](#configuration)
- [API Documentation](#api-documentation)
- [Testing](#testing)
- [Deployment Guide](#deployment-guide)
- [Known Limitations / Honest Scope Notes](#known-limitations--honest-scope-notes)
- [Future Improvements](#future-improvements)

---

## Overview

The platform lets an operator register network devices (routers, switches,
Linux servers, cloud servers), then continuously monitors them:

- **Reachability & latency** — ICMP ping, packet loss %
- **Host resource usage** — CPU / memory / disk (for servers)
- **Automated alerting** — configurable thresholds trigger alerts, grouped
  into incidents, with email notification
- **Incident management** — open → acknowledge → resolve, with a full
  timeline of every alert and status change
- **Live dashboard feed** — a WebSocket channel broadcasts device status
  changes in real time
- **REST API** — versioned (`/api/v1`), paginated, filterable, sortable,
  rate-limited, fully documented via OpenAPI/Swagger

### Tech Stack

| Layer | Technology |
|---|---|
| Language | Python 3.12+ |
| Web framework | FastAPI |
| Database | PostgreSQL (SQLite for tests) |
| ORM | SQLAlchemy 2.0 (declarative + repository pattern) |
| Auth | JWT access + refresh tokens, bcrypt hashing |
| Cache / broker | Redis |
| Background jobs | Celery + Celery Beat |
| Realtime | WebSockets |
| Metrics | Prometheus (`/metrics`) |
| Logging | Structured JSON (`python-json-logger`) |
| Containerization | Docker + Docker Compose |
| Testing | Pytest, pytest-cov, pytest-mock |
| CI | GitHub Actions |

---

## Architecture

```mermaid
flowchart TB
    subgraph Clients
        UI[Dashboard / API Clients]
    end

    subgraph API["FastAPI App (app.main)"]
        MW[Middleware: CORS, Rate Limiting, Request Logging]
        Routers["Routers: auth, devices, monitoring, incidents, ws"]
        Services["Services: AuthService, DeviceService, AlertEngineService, IncidentService"]
        Repos["Repositories: UserRepo, DeviceRepo, MetricRepo, AlertRepo, IncidentRepo"]
    end

    subgraph Async["Background Processing"]
        Beat[Celery Beat Scheduler]
        Worker[Celery Worker Pool]
        Probe[ProbeService: ICMP ping + psutil]
    end

    subgraph Data
        PG[(PostgreSQL)]
        Redis[(Redis: cache + broker)]
    end

    UI -- HTTP/REST --> MW --> Routers --> Services --> Repos --> PG
    UI -- WebSocket --> Routers

    Beat -- "every 60s" --> Redis
    Redis --> Worker
    Worker --> Probe
    Worker --> Repos
    Worker -- "new alerts" --> Notify[NotificationService: SMTP]
    Worker -- "status change" --> Routers

    Services -.metrics.-> Prom[/Prometheus /metrics/]
```

**Why this shape:**
- **Routers never contain business logic.** They validate input, call a
  service, and translate the result/exception into an HTTP response.
- **Services own business rules** (e.g. "3 consecutive failed pings before
  marking a device offline") and are framework-agnostic — they don't know
  about FastAPI, HTTP status codes, or Depends().
- **Repositories own persistence.** Services never write raw SQLAlchemy
  queries; they call repository methods. This is what makes services
  testable against a plain SQLite session without mocking the DB layer.
- **Celery workers reuse the exact same services** the API uses (e.g.
  `AlertEngineService`), so alert logic is defined once, not duplicated
  between "the API path" and "the scheduled check path."

---

## Data Model (ER Diagram)

```mermaid
erDiagram
    USER ||--o{ DEVICE : owns
    DEVICE ||--o{ METRIC : "reports"
    DEVICE ||--o{ ALERT : "raises"
    DEVICE ||--o{ INCIDENT : "affected by"
    INCIDENT ||--o{ ALERT : groups

    USER {
        string id PK
        string email
        string hashed_password
        string full_name
        enum role
        bool is_active
        datetime created_at
    }

    DEVICE {
        string id PK
        string name
        string ip_address
        enum device_type
        enum status
        string location
        string owner_id FK
        int consecutive_failed_checks
        datetime created_at
        datetime updated_at
    }

    METRIC {
        string id PK
        string device_id FK
        bool is_reachable
        float latency_ms
        float packet_loss_pct
        float cpu_pct
        float memory_pct
        float disk_pct
        float bandwidth_mbps
        datetime collected_at
    }

    ALERT {
        string id PK
        string device_id FK
        string incident_id FK
        enum alert_type
        enum severity
        enum status
        string message
        datetime created_at
        datetime resolved_at
    }

    INCIDENT {
        string id PK
        string title
        enum severity
        enum status
        string device_id FK
        string opened_by
        datetime created_at
        datetime resolved_at
    }
```

---

## Alert Lifecycle (Sequence Diagram)

```mermaid
sequenceDiagram
    participant Beat as Celery Beat
    participant Worker as Celery Worker
    participant Probe as ProbeService
    participant Engine as AlertEngineService
    participant DB as PostgreSQL
    participant Notify as NotificationService (SMTP)
    participant WS as WebSocket Clients

    Beat->>Worker: check_all_devices() [every 60s]
    Worker->>DB: fetch all device IDs
    loop for each device
        Worker->>Probe: probe(ip_address)
        Probe-->>Worker: ProbeResult (latency, packet_loss, reachable)
        Worker->>DB: persist Metric
        Worker->>Engine: process_metric(device, metric)
        Engine->>Engine: evaluate_metric() [pure function]
        alt threshold breached AND no open alert of this type
            Engine->>DB: create Alert
            Engine->>DB: create or reuse open Incident
            Engine-->>Worker: new Alert
            Worker->>Notify: send_alert_email(alert)
        else already alerted / healthy
            Engine-->>Worker: [] (no new alert)
        end
        Engine->>DB: update Device.status
    end
    Note over Worker,WS: Live WebSocket push from the worker is NOT wired up yet<br/>(see Known Limitations) — clients currently need to poll<br/>GET /monitoring/devices/{id}/metrics/latest
```

---

## Folder Structure

```
network-monitor/
├── app/
│   ├── core/            # config, security (JWT/hashing), logging, DI wiring
│   ├── db/               # SQLAlchemy engine/session setup
│   ├── models/           # ORM models: User, Device, Metric, Alert, Incident
│   ├── schemas/          # Pydantic request/response models
│   ├── repositories/     # Repository-pattern data access (base + per-entity)
│   ├── services/         # Business logic: auth, devices, alert engine, incidents
│   ├── routers/          # FastAPI routers (thin — no business logic)
│   ├── middleware/       # Rate limiting, request logging
│   ├── workers/          # Celery app + scheduled tasks
│   └── main.py           # FastAPI app factory / entrypoint
├── tests/                 # pytest suite (unit + integration), 95% coverage
├── .github/workflows/     # GitHub Actions CI
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── requirements-dev.txt
├── pyproject.toml         # black/ruff/pytest/coverage config
├── .pre-commit-config.yaml
├── .env.example
└── README.md
```

---

## Installation

### Option A — Docker Compose (recommended)

```bash
git clone <this-repo>
cd network-monitor
cp .env.example .env      # edit SECRET_KEY and SMTP settings
docker compose up --build
```

This starts: `api` (FastAPI on :8000), `worker` (Celery), `beat` (scheduler),
`postgres`, and `redis`.

Once up:
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc
- Health check: http://localhost:8000/health
- Prometheus metrics: http://localhost:8000/metrics

### Option B — Local development

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

cp .env.example .env
# point DATABASE_URL at a local Postgres, or use sqlite:///./dev.db for a quick start

uvicorn app.main:app --reload

# in separate terminals:
celery -A app.workers.celery_app worker --loglevel=info
celery -A app.workers.celery_app beat --loglevel=info
```

---

## Configuration

All configuration is via environment variables (see `.env.example`), loaded
through `app/core/config.py` (pydantic-settings). Key groups:

- **Security**: `SECRET_KEY`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`
- **Database / broker**: `DATABASE_URL`, `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`
- **Monitoring cadence**: `MONITOR_INTERVAL_SECONDS` (default: 60)
- **Alert thresholds**: `CPU_ALERT_THRESHOLD`, `MEMORY_ALERT_THRESHOLD`, `DISK_ALERT_THRESHOLD`,
  `PACKET_LOSS_ALERT_THRESHOLD`, `LATENCY_ALERT_THRESHOLD_MS`, `OFFLINE_AFTER_MISSED_CHECKS`
- **SMTP**: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `ALERT_EMAIL_FROM`, `ALERT_EMAIL_TO`

---

## API Documentation

Full interactive documentation is auto-generated at `/docs` (Swagger) and
`/redoc`. Summary of the main resource groups, all under `/api/v1`:

| Method | Path | Description |
|---|---|---|
| POST | `/auth/signup` | Register a new user |
| POST | `/auth/login` | Authenticate, receive access + refresh tokens |
| POST | `/auth/refresh` | Exchange a refresh token for a new access token |
| POST | `/devices` | Register a device |
| GET | `/devices` | List devices (filter by type/status, paginate, sort) |
| GET | `/devices/{id}` | Get a single device |
| PATCH | `/devices/{id}` | Update a device |
| DELETE | `/devices/{id}` | Remove a device |
| POST | `/monitoring/devices/{id}/metrics` | Ingest a telemetry sample, run the alert engine |
| GET | `/monitoring/devices/{id}/metrics` | Metric history for a device |
| GET | `/monitoring/devices/{id}/metrics/latest` | Latest metric sample |
| GET | `/alerts?device_id=` | Open alerts for a device |
| POST | `/incidents/{id}/resolve` | Resolve an incident (and its alerts) |
| GET | `/incidents/{id}/timeline` | Chronological event timeline |
| WS | `/ws/device-status` | Device status push channel (not yet fed automatically — see Known Limitations) |

All endpoints except `/auth/*` and `/health` require a Bearer access token.

---

## Testing

```bash
pytest -q --cov=app --cov-report=term-missing
ruff check app tests --line-length 120
black --check app tests --line-length 120
```

**Actual results from this codebase, verified before writing this README:**

```
75 passed in ~19s
Coverage: 95% (app/)
ruff: All checks passed!
black: All done! 59 files unchanged.
```

The test suite is split by layer:
- **Pure logic** (`test_alert_engine_logic.py`) — the threshold-evaluation
  function has no I/O, so it's exhaustively tested with no mocks at all.
- **Service layer** (`test_auth_service.py`, `test_device_service.py`,
  `test_alert_engine_service.py`) — uses a real in-memory SQLite session,
  no HTTP.
- **API layer** (`test_api_*.py`) — full FastAPI `TestClient` requests,
  including auth flows, pagination, and error responses.
- **Workers** (`test_celery_tasks.py`) — Celery tasks invoked synchronously
  (`.run()`) with the DB session and network probe mocked out.
- **External I/O** (`test_probe_service.py`, `test_notification_service.py`)
  — ping and SMTP are mocked so tests are fast and don't depend on network
  access or a real mail server.

---

## Deployment Guide

1. Provision managed PostgreSQL and Redis (e.g. RDS + ElastiCache, or Cloud
   SQL + Memorystore).
2. Set real environment variables (never commit `.env`) — at minimum a
   strong random `SECRET_KEY`, the managed `DATABASE_URL`/`REDIS_URL`, and
   SMTP credentials.
3. Replace `Base.metadata.create_all()` (used for local/dev convenience)
   with **Alembic migrations** before running against a shared database —
   see [Known Limitations](#known-limitations--honest-scope-notes).
4. Build and push the image: `docker build -t your-registry/netmon-api:tag .`
5. Deploy `api`, `worker`, and `beat` as separate services/replicas (the
   API can scale horizontally; run exactly one `beat` scheduler).
6. Put a reverse proxy / load balancer (nginx, ALB, etc.) in front of `api`
   for TLS termination.
7. Point Prometheus at `/metrics` on each API replica; ship JSON logs to
   your log aggregator of choice (they're already structured for this).

---

## Known Limitations / Honest Scope Notes

This was built as a thorough reference implementation, not audited
production software. Specifically:

- **No Alembic migrations yet.** The app calls `Base.metadata.create_all()`
  on startup for simplicity. This is fine for local dev and this demo, but
  a real production deployment needs versioned migrations — this is the
  single highest-priority follow-up.
- **ICMP ping requires `CAP_NET_RAW`.** The `ping3` library needs raw socket
  access; the Docker Compose file grants this capability to the `worker`
  container only. Running the worker without it will cause every probe to
  report "unreachable."
- **WebSocket broadcast is not connected to the monitoring pipeline yet.**
  `/ws/device-status` and `ConnectionManager.broadcast()` exist and are
  tested (a client can connect), but no code path currently calls
  `broadcast()` when a device's status changes. This is also an
  architectural gap, not just a missing line: Celery workers run in a
  **separate process** from the FastAPI API process, so even calling
  `broadcast()` from a task would only reach an empty, worker-local
  `ConnectionManager` — not the clients connected to the API. Wiring this
  up for real requires the worker to publish status changes through Redis
  pub/sub, which the API process subscribes to and then broadcasts to its
  own local WebSocket connections. Until that's built, clients should poll
  `GET /monitoring/devices/{id}/metrics/latest`. This is the same
  underlying fix needed for multi-replica scaling below, so it's worth
  doing once, correctly.
- **No RBAC enforcement on most routes yet.** The `role` field and
  `require_roles()` dependency exist, but only a couple of routes actually
  restrict by role. Extending this is straightforward but not done for
  every endpoint.
- **Coverage is 95% on `app/`, not on Docker/CI itself.** The test numbers
  above were verified by actually running the tools; the Docker build and
  the GitHub Actions workflow were validated by syntax and by replicating
  each CI step locally, not by an actual `docker build` (no Docker daemon
  was available in the environment this was built in) or a real Actions
  run. Please build/run these once yourself before relying on them.
- **No frontend dashboard.** This repo is the backend platform only.

---

## Future Improvements

- Alembic migrations + a proper schema versioning strategy
- Redis pub/sub-backed WebSocket broadcasting for multi-replica deployments
- Per-route RBAC enforcement and an admin-only device management mode
- A lightweight monitoring agent (rather than reading local `psutil` stats
  as a stand-in) that runs on each monitored host and pushes metrics
  directly to `/monitoring/devices/{id}/metrics`
- Alert de-duplication windows and escalation policies (e.g. page after N
  minutes unresolved)
- A React/Next.js dashboard consuming this API + WebSocket feed
- API key auth for machine-to-machine agent reporting, separate from user JWTs
