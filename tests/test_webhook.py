import pytest
import hmac
import hashlib
import json
from app.config import settings

SECRET = settings.WEBHOOK_SECRET

def compute_signature(secret, body):
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()

@pytest.mark.asyncio
async def test_webhook_missing_signature(client):
    payload = {
        "message_id": "m1",
        "from": "+123",
        "to": "+456",
        "ts": "2025-01-01T00:00:00Z",
        "text": "hi"
    }
    response = await client.post("/webhook", json=payload)
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid signature"

@pytest.mark.asyncio
async def test_webhook_invalid_signature(client):
    payload = {"message_id": "m1", "from": "+123", "to": "+456", "ts": "2025-01-01T00:00:00Z"}
    response = await client.post(
        "/webhook", 
        json=payload,
        headers={"X-Signature": "invalid"}
    )
    assert response.status_code == 401

@pytest.mark.asyncio
async def test_webhook_success(client):
    payload = {
        "message_id": "m1",
        "from": "+919876543210",
        "to": "+14155550100",
        "ts": "2025-01-15T10:00:00Z",
        "text": "Hello"
    }
    body_str = json.dumps(payload)
    # Note: json.dumps might add spaces or not depending on default separators.
    # Requests usually sends tight json. 
    # Let's rely on client.post(json=...) to serialize, but we need exact bytes for HMAC.
    # Httpx json serialization behavior needed to match our manual computation.
    # Better: compute signature on what we send.
    # But client.post(json=...) serializes internally.
    # We should serialize manually and pass as content to be sure.
    
    sig = compute_signature(SECRET, body_str)
    
    response = await client.post(
        "/webhook",
        content=body_str,
        headers={
            "X-Signature": sig,
            "Content-Type": "application/json"
        }
    )
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

@pytest.mark.asyncio
async def test_webhook_duplicate(client):
    payload = {
        "message_id": "m2", 
        "from": "+1", 
        "to": "+2", 
        "ts": "2025-01-01T00:00:00Z"
    }
    body_str = json.dumps(payload)
    sig = compute_signature(SECRET, body_str)
    headers = {"X-Signature": sig, "Content-Type": "application/json"}
    
    # First insert
    res1 = await client.post("/webhook", content=body_str, headers=headers)
    assert res1.status_code == 200
    
    # Second insert
    res2 = await client.post("/webhook", content=body_str, headers=headers)
    assert res2.status_code == 200 # Idempotent

@pytest.mark.asyncio
async def test_webhook_validation_error(client):
    # Missing required field
    payload = {"message_id": "m3"} 
    body_str = json.dumps(payload)
    sig = compute_signature(SECRET, body_str)
    
    response = await client.post(
        "/webhook",
        content=body_str,
        headers={"X-Signature": sig, "Content-Type": "application/json"}
    )
    assert response.status_code == 422
