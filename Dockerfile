FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv

# System deps: gcc for psycopg2/bcrypt builds, iputils-ping for real ICMP checks.
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc \
        libpq-dev \
        iputils-ping \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app

# Runs as a non-root user in production.
RUN useradd --create-home appuser
USER appuser

EXPOSE 8000

# PORT is set by hosts such as Render; defaults to 8000 locally.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
