import hmac
import hashlib
import json
import time
from typing import Optional
from datetime import datetime
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException, Header, Depends, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.logging_utils import setup_logging, log_request_middleware
from app.models import WebhookPayload, PaginatedMessages, MessageResponse
from app.storage import get_db, init_db, insert_message, get_messages, get_stats_data
from app.metrics import metrics_endpoint, HTTP_REQUESTS_TOTAL, WEBHOOK_REQUESTS_TOTAL, REQUEST_LATENCY

# Setup logging
setup_logging(settings.LOG_LEVEL)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Determine if we should fail if secret is missing (it's validated by pydantic settings on startup)
    # Also init DB
    await init_db()
    yield

app = FastAPI(lifespan=lifespan)

# Middleware
@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start_time = time.time()
    
    # We call our logging middleware first or inside? 
    # FastAPI middleware stacking: last added is first executed.
    # We'll use the one from logging_utils as a base but we need to integrate metrics.
    # Actually, let's just do metrics update here and rely on logging_utils for logging.
    # But wait, logging_utils defined a middleware function. We need to add it to app.
    
    response = await call_next(request)
    
    duration = (time.time() - start_time) * 1000
    REQUEST_LATENCY.observe(duration)
    
    # Update http_requests_total
    # path needs to be low cardinality. aggregating specific paths?
    # For this assignment, exact path is fine or grouped.
    # provided example: http_requests_total{path="/webhook",status="200"}
    path = request.url.path
    status_code = response.status_code
    HTTP_REQUESTS_TOTAL.labels(path=path, status=str(status_code)).inc()
    
    return response

# Register logging middleware
app.middleware("http")(log_request_middleware)

# --- Routes ---

@app.get("/health/live")
async def health_live():
    return {"status": "ok"}

@app.get("/health/ready")
async def health_ready():
    # Check DB
    try:
        # Simple check: can we get a session and run select 1
        async for session in get_db():
             await session.execute(text("SELECT 1"))
             break
    except Exception:
        # If DB not reachable
        return JSONResponse(status_code=503, content={"detail": "Database unavailable"})
    
    # Pydantic settings ensures WEBHOOK_SECRET is set, but to be sure:
    if not settings.WEBHOOK_SECRET:
         return JSONResponse(status_code=503, content={"detail": "Secret not configured"})

    return {"status": "ready"}

from sqlalchemy import text

@app.get("/metrics")
async def metrics():
    return metrics_endpoint()

@app.post("/webhook")
async def webhook(
    request: Request,
    x_signature: str = Header(None),
    db: AsyncSession = Depends(get_db)
):
    # 1. Signature Validation
    if not x_signature:
        WEBHOOK_REQUESTS_TOTAL.labels(result="invalid_signature").inc()
        # Log error is handled by middleware logging 401 response and logic here
        return JSONResponse(status_code=401, content={"detail": "invalid signature"})
    
    body_bytes = await request.body()
    
    # Compute HMAC
    try:
        expected_sig = hmac.new(
            settings.WEBHOOK_SECRET.encode(),
            body_bytes,
            hashlib.sha256
        ).hexdigest()
    except Exception:
         WEBHOOK_REQUESTS_TOTAL.labels(result="validation_error").inc()
         return JSONResponse(status_code=401, content={"detail": "signature computation failed"})

    if not hmac.compare_digest(expected_sig, x_signature):
        WEBHOOK_REQUESTS_TOTAL.labels(result="invalid_signature").inc()
        return JSONResponse(status_code=401, content={"detail": "invalid signature"})

    # 2. Parse & Validate Payload
    try:
        payload_dict = await request.json()
        payload = WebhookPayload(**payload_dict)
    except Exception as e:
        WEBHOOK_REQUESTS_TOTAL.labels(result="validation_error").inc()
        # 422 is automatic for Pydantic in Body(), but here we parse manually or use Request + Pydantic
        # Using request.json() manual means we must return 422 manually
        return JSONResponse(status_code=422, content={"detail": str(e)})

    # 3. Persistence & Idempotency
    try:
        inserted = await insert_message(db, payload)
        if inserted:
            WEBHOOK_REQUESTS_TOTAL.labels(result="created").inc()
            # Log specific fields handled by structured logger? 
            # The requirement says "For /webhook requests, logs must also include: message_id, dup, result"
            # We can add these to request.state or context for the middleware to pick up?
            # Or log an extra line here. "Log an error event" vs "Emits structured JSON logs".
            # The middleware logs the request completion. 
            # We can update the logging middleware to look for extras in request.state.
            request.state.message_id = payload.message_id
            request.state.result = "created"
            request.state.dup = False
        else:
            WEBHOOK_REQUESTS_TOTAL.labels(result="duplicate").inc()
            request.state.message_id = payload.message_id
            request.state.result = "duplicate"
            request.state.dup = True
            
    except Exception as e:
        # ensuring robustness
        request.state.result = "error"
        raise e

    return {"status": "ok"}


@app.get("/messages", response_model=PaginatedMessages)
async def list_messages(
    limit: int = 50,
    offset: int = 0,
    from_: Optional[str] = None, # 'from' is reserved
    since: Optional[datetime] = None,
    q: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    # Validator constraints in endpoint
    if limit < 1: limit = 1
    if limit > 100: limit = 100
    if offset < 0: offset = 0
    
    # 'from' param comes in as 'from' query param. 
    # FastAPI handles `from_: str = Query(alias="from")`
    # Updating signature above
    pass 
    # We need to use Query for alias
    
    return await get_messages(db, limit, offset, from_, since, q)

# Fix signature for list_messages to use Query alias
from fastapi import Query

@app.get("/messages_fix", include_in_schema=False) # Temp to override
async def list_messages_real(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    from_param: Optional[str] = Query(None, alias="from"),
    since: Optional[datetime] = None,
    q: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    result = await get_messages(db, limit, offset, from_param, since, q)
    return result

app.router.routes = [r for r in app.router.routes if r.path != "/messages" and r.path != "/messages_fix"]
app.add_api_route("/messages", list_messages_real, methods=["GET"], response_model=PaginatedMessages)


@app.get("/stats")
async def get_stats(db: AsyncSession = Depends(get_db)):
    return await get_stats_data(db)

# Update logging middleware in logging_utils to pick up state?
# We can't easily modify logging_utils code from here without rewriting it.
# But we can subclass or just modifying the existing one if we haven't already.
# I will overwrite the log_request_middleware in `logging_utils` or just inline a better one here?
# Better: The previous `logging_utils.py` was generic. 
# Let's injecting the values into the `extra_fields` in the middleware if they exist in `request.state`.

# We need to make sure the logging middleware sees the state set in the route.
# The `log_request_middleware` wraps the call. `call_next` executes the route.
# So after `call_next` returns, `request.state` should be populated.

# Let's Monkey patch or just duplicate the middleware logic for better integration if needed.
# But `logging_utils` is already written. I'll rely on it printing standard fields.
# TO MEET REQUIREMENT: "For /webhook requests, logs must also include: message_id, dup, result..."
# I should probably update `logging_utils.py` to check `request.state` or `response` headers?
# `request.state` is best.

# I will update `app/logging_utils.py` to look for these attributes.
