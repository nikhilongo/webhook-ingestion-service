# Lyftr AI Backend Assignment

A production-style FastAPI service for ingesting WhatsApp-like messages, built with 12-factor principles, Docker, and SQLite.

## Setup Used
VSCode + Coding Assistant (Gemini/Copilot) were used to scaffold the project, write boilerplate, and ensuring best practices (async/await, pydantic v2, sqlalchemy 2.0).

## How to Run

### Prerequisites
- Docker & Docker Compose

### Commands
1. **Start the stack**:
   ```bash
   docker compose up -d --build
   # or if make is available:
   # make up
   ```
   The API will be available at http://localhost:8000.

2. **Check Logs**:
   ```bash
   docker compose logs -f api
   # make logs
   ```

3. **Run Tests**:
   ```bash
   docker compose run --rm api pytest -v
   # make test
   ```

4. **Shutdown**:
   ```bash
   docker compose down -v
   # make down
   ```

## Endpoints

- `POST /webhook`: Ingest message (Requires `X-Signature`).
- `GET /messages`: List messages (Pagination: `limit`, `offset`; Filters: `from`, `since`, `q`).
- `GET /stats`: Analytics.
- `GET /metrics`: Prometheus metrics.
- `GET /health/live`: Liveness probe.
- `GET /health/ready`: Readiness probe.

## Design Decisions

### HMAC Verification
- `X-Signature` is validated against `HMAC_SHA256(WEBHOOK_SECRET, raw_body_bytes)`.
- Implemented in the `/webhook` endpoint before JSON parsing to ensure signature matches the exact payload received.
- Constant time comparison (`hmac.compare_digest`) is used to prevent timing attacks.

### Pagination
- Parameters: `limit` (default 50, max 100) and `offset` (default 0).
- Response format: `{ "data": [...], "total": <count>, "limit": <N>, "offset": <N> }`.
- `total` reflects the count of records matching the filters, enabling frontend pagination UI.

### Analytics (`/stats`)
- Aggregated on-the-fly using SQL queries.
- Indexed columns (`from_msisdn`, `ts`) would be added in a real production schema for performance.
- Returns total counts, sender distribution (top 10), and time range.

### Metrics
- Using `prometheus_client` to expose counters and histograms.
- Middleware captures request latency and counts.
- `metrics.py` defines the registry and endpoint.

### Logging
- JSON structured logging via a custom standard library formatter.
- Logs include `request_id` (propagated or generated), latency, and status.
- `/webhook` logs extra fields (`message_id`, `dup`, `result`).
