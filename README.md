# Network Telemetry & Fault Detection Engine

A distributed backend platform for monitoring network devices and servers:
telemetry collection, automated failure detection, alerting, and incident
management — exposed through a versioned REST API and WebSockets.

[![CI](https://img.shields.io/badge/CI-GitHub_Actions-blue)](.github/workflows/ci.yml)
[![Coverage](https://img.shields.io/badge/coverage-99%25-brightgreen)](#testing)
[![Python](https://img.shields.io/badge/python-3.12-blue)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688)](https://fastapi.tiangolo.com/)

> **Status note:** this is a from-scratch reference implementation, not a
> battle-tested production system. The [Known Limitations](#known-limitations--honest-scope-notes)
> section at the bottom is deliberately explicit about what's simplified.
> All numbers in this README (98 tests, 99% coverage, lint/format clean) were
> measured by running `pytest`, `ruff`, and `black` against this codebase,
> and the full Docker Compose stack was run against real PostgreSQL and Redis.

**Live API (Swagger UI): https://network-telemetry-api.onrender.com/docs**
— free Render instance running the API only, on SQLite. It sleeps when idle (the first
request can take ~1 minute) and its data resets on every restart. See
[Deployment Guide](#deployment-guide) for what it does and doesn't include.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/AnnieMahajan454/Network-Telemetry-and-Fault-Detection-Engine)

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
    Note over Worker,WS: Status changes found by the worker are NOT pushed to WebSocket clients yet<br/>(separate process, see Known Limitations). Samples ingested through<br/>POST /monitoring/devices/{id}/metrics ARE broadcast.
```

---

## Folder Structure

```
Network-Telemetry-and-Fault-Detection-Engine/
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
├── tests/                 # pytest suite (unit + integration), 99% coverage
├── .github/workflows/     # GitHub Actions CI
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── requirements-dev.txt
├── render.yaml            # Render Blueprint for the hosted demo
├── pyproject.toml         # black/ruff/pytest/coverage config
├── .pre-commit-config.yaml
├── .env.example
└── README.md
```

---

## Installation

### Option A — Docker Compose (recommended)

```bash
git clone https://github.com/AnnieMahajan454/Network-Telemetry-and-Fault-Detection-Engine.git
cd Network-Telemetry-and-Fault-Detection-Engine
cp .env.example .env      # edit SECRET_KEY and SMTP settings
docker compose up --build
# Postgres/Redis already running on the host? Pick other host ports:
# POSTGRES_HOST_PORT=5437 REDIS_HOST_PORT=6380 docker compose up --build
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
| GET | `/auth/me` | The current user |
| POST | `/devices` | Register a device |
| GET | `/devices` | List devices (filter by type/status, paginate, sort) |
| GET | `/devices/{id}` | Get a single device |
| PATCH | `/devices/{id}` | Update a device |
| DELETE | `/devices/{id}` | Remove a device |
| POST | `/monitoring/devices/{id}/metrics` | Ingest a telemetry sample, run the alert engine |
| GET | `/monitoring/devices/{id}/metrics` | Metric history for a device |
| GET | `/monitoring/devices/{id}/metrics/latest` | Latest metric sample |
| GET | `/alerts?device_id=&status=` | Alerts on your devices (open by default) |
| GET | `/incidents?status=` | List incidents |
| GET | `/incidents/{id}` | Get a single incident |
| POST | `/incidents/{id}/acknowledge` | Acknowledge an open incident |
| POST | `/incidents/{id}/resolve` | Resolve an incident (and its alerts) |
| GET | `/incidents/{id}/timeline` | Chronological event timeline |
| WS | `/ws/device-status?token=` | Device status push channel (fed by REST ingestion — see Known Limitations) |

All endpoints except `/auth/signup`, `/auth/login`, `/auth/refresh` and `/health` require a Bearer
access token (the WebSocket takes it as the `token` query parameter, since browsers cannot set
headers on a WebSocket). Login is the OAuth2 password flow (`username` = e-mail), so the
**Authorize** button in Swagger UI works directly.

**Roles:** `admin` sees every device; `operator` (the default at signup) manages its own devices
and incidents; `viewer` is read-only.

---

## Testing

```bash
pytest -q --cov=app --cov-report=term-missing
ruff check app tests --line-length 120
black --check app tests --line-length 120
```

**Actual results from this codebase, verified before writing this README:**

```
98 passed in ~30s
Coverage: 99% (app/, 1095 statements, 1 missed)
ruff: All checks passed!
black: All done! 62 files would be left unchanged.
```

The test suite is split by layer:
- **Pure logic** (`test_alert_engine_logic.py`) — the threshold-evaluation
  function has no I/O, so it's exhaustively tested with no mocks at all.
- **Service layer** (`test_auth_service.py`, `test_device_service.py`,
  `test_alert_engine_service.py`) — uses a real in-memory SQLite session,
  no HTTP.
- **API layer** (`test_api_*.py`) — full FastAPI `TestClient` requests,
  including auth flows, RBAC, ownership scoping, pagination, the incident
  lifecycle, WebSocket push, rate limiting and error responses.
- **Workers** (`test_celery_tasks.py`) — Celery tasks invoked synchronously
  (`.run()`) against the in-memory database, with the network probe and
  SMTP mocked out.
- **External I/O** (`test_probe_service.py`, `test_notification_service.py`)
  — ping and SMTP are mocked so tests are fast and don't depend on network
  access or a real mail server.

---

## Deployment Guide

### Hosted demo (Render, free tier)

[render.yaml](render.yaml) is a Render Blueprint that runs the **API container only**,
on SQLite in `/tmp`, with a generated `SECRET_KEY`. That is enough to try every endpoint
from Swagger UI (push samples to `POST /monitoring/devices/{id}/metrics` to drive the
alert engine), but it is a demo, not a deployment:

- no Celery worker/beat (Render has no free background workers), so devices are not
  pinged on a schedule;
- the free instance sleeps after ~15 idle minutes and SQLite data is lost on restart.

To deploy your own copy: Render dashboard → **New → Blueprint** → pick this repo.

### Production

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
- **WebSocket broadcast only covers REST ingestion.** When a sample pushed to
  `POST /monitoring/devices/{id}/metrics` changes a device's status, the API
  broadcasts a `device_status_changed` event to `/ws/device-status` (tested).
  Status changes found by the scheduled Celery checks are **not** broadcast:
  workers run in a **separate process** from the API, so calling
  `broadcast()` from a task would only reach an empty, worker-local
  `ConnectionManager` — not the clients connected to the API. Wiring this
  up for real requires the worker to publish status changes through Redis
  pub/sub, which the API process subscribes to and then broadcasts to its
  own local WebSocket connections. Until that's built, clients should poll
  `GET /monitoring/devices/{id}/metrics/latest` for worker-checked devices. This is the same
  underlying fix needed for multi-replica scaling below, so it's worth
  doing once, correctly.
- **RBAC is coarse.** Three roles (`admin`, `operator`, `viewer`) are enforced
  on every write route via `require_roles()`, and non-admins only ever see
  their own devices. There are no finer-grained permissions (teams, shared
  devices, per-device grants) and no endpoint to change a user's role — promote
  an admin directly in the database.
- **Host stats are a stand-in.** For server-type devices the worker reports
  `psutil` CPU/memory/disk of the machine *the worker runs on*, not of the
  monitored host. A real deployment needs an agent on each host pushing to
  the ingestion endpoint (see Future Improvements).
- **Coverage is 99% on `app/`, not on Docker/CI itself.** `docker compose up
  --build` was run locally against real PostgreSQL 16 and Redis 7: beat
  scheduled the checks, the worker pinged a reachable and an unreachable
  device, and the unreachable one went `offline` with a critical incident
  after 3 cycles. The CI workflow builds and smoke-tests the image.
- **No frontend dashboard.** This repo is the backend platform only.

---

## Future Improvements

- Alembic migrations + a proper schema versioning strategy
- Redis pub/sub-backed WebSocket broadcasting, so worker-detected status changes
  reach clients and multiple API replicas work
- Per-route RBAC enforcement and an admin-only device management mode
- A lightweight monitoring agent (rather than reading local `psutil` stats
  as a stand-in) that runs on each monitored host and pushes metrics
  directly to `/monitoring/devices/{id}/metrics`
- Alert de-duplication windows and escalation policies (e.g. page after N
  minutes unresolved)
- A React/Next.js dashboard consuming this API + WebSocket feed
- API key auth for machine-to-machine agent reporting, separate from user JWTs
