import logging
import sys
import json
import time
from typing import Callable
from fastapi import Request, Response
from starlette.background import BackgroundTask
# We will use python's standard logging but format as JSON
# This matches the requirement for structured JSON logs without needing structlog complexity if not desired, 
# but structlog is cleaner. Let's use a custom formatter with standard logging for simplicity and control.

class JSONFormatter(logging.Formatter):
    def format(self, record):
        log_record = {
            "ts": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "message": record.getMessage(),
            "logger": record.name,
        }
        # Merge extra fields
        if hasattr(record, "extra_fields"):
            log_record.update(record.extra_fields)
        
        # Add exception info if present
        if record.exc_info:
            log_record["exc_info"] = self.formatException(record.exc_info)

        return json.dumps(log_record)

def setup_logging(log_level: str):
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    
    handler = logging.StreamHandler(sys.stdout)
    formatter = JSONFormatter(datefmt="%Y-%m-%dT%H:%M:%SZ") # ISO-8601-ish
    # Ideally use datetime.utcnow().isoformat() + 'Z' in the formatter logic for true ISO-8601 with Z
    # But logging.Formatter.formatTime is limited. 
    # Let's override formatTime or just handle `ts` manually in constructing log dict if needed.
    # For now, standard datefmt is close enough or we can tweak.
    handler.setFormatter(formatter)
    
    # Remove existing handlers
    root_logger.handlers = []
    root_logger.addHandler(handler)

# Middleware for request logging
async def log_request_middleware(request: Request, call_next: Callable):
    start_time = time.time()
    request_id = request.headers.get("X-Request-ID", str(time.time())) # Fallback if not provided, usually uuid
    
    # We might want to generate a UUID if not present
    import uuid
    if not request.headers.get("X-Request-ID"):
        request_id = str(uuid.uuid4())

    # Add request_id to request state or context
    request.state.request_id = request_id

    response = await call_next(request)
    
    latency_ms = (time.time() - start_time) * 1000
    
    extra_fields = {
        "request_id": request_id,
        "method": request.method,
        "path": request.url.path,
        "status": response.status_code,
        "latency_ms": round(latency_ms, 2)
    }

    # Add specific fields for webhook if present
    if hasattr(request.state, "message_id"):
        extra_fields["message_id"] = request.state.message_id
    if hasattr(request.state, "dup"):
        extra_fields["dup"] = request.state.dup
    if hasattr(request.state, "result"):
        extra_fields["result"] = request.state.result
    
    # Helper to log with these fields. 
    # Since we can't easily pass extras to the logger in a generic way without using a robust library like structlog,
    # we can just construct the dict and log it directly or use an adapter.
    # But the requirement says "Logs must be valid JSON per line".
    # The JSONFormatter above handles `extra_fields` attr on record.
    
    # Use a specific logger for structured output properties
    # uvicorn.access might duplicate this, so in a real app we'd configure logging config to disable uvicorn.access or route it.
    # Here we just ensure our app logger emits the JSON line.
    
    req_logger = logging.getLogger("app.request")
    req_logger.info("request_completed", extra={"extra_fields": extra_fields})

    return response
