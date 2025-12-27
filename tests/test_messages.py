import pytest
import json
import hmac
import hashlib
from app.config import settings
from datetime import datetime

SECRET = settings.WEBHOOK_SECRET

def sign_and_send(client, payload):
    body = json.dumps(payload)
    sig = hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
    return client.post(
        "/webhook", 
        content=body, 
        headers={"X-Signature": sig, "Content-Type": "application/json"}
    )

@pytest.mark.asyncio
async def test_messages_pagination(client):
    # Seed messages
    for i in range(5):
        await sign_and_send(client, {
            "message_id": f"msg_{i}",
            "from": "+100",
            "to": "+200",
            "ts": f"2025-01-01T10:0{i}:00Z",
            "text": f"text {i}"
        })
    
    # Test list default
    res = await client.get("/messages")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 5
    assert len(data["data"]) == 5
    
    # Test limit offset
    res = await client.get("/messages?limit=2&offset=1")
    data = res.json()
    assert len(data["data"]) == 2
    assert data["data"][0]["message_id"] == "msg_1" # sorted by ts asc. msg_0 is first. msg_1 is second.

@pytest.mark.asyncio
async def test_messages_filters(client):
    # Seed
    await sign_and_send(client, {"message_id": "f1", "from": "+999", "to": "+1", "ts": "2025-02-01T00:00:00Z", "text": "target"})
    await sign_and_send(client, {"message_id": "f2", "from": "+888", "to": "+1", "ts": "2025-02-02T00:00:00Z", "text": "other"})
    
    # Filter by from
    res = await client.get("/messages", params={"from": "+999"})
    data = res.json()
    assert data["total"] == 1
    assert data["data"][0]["message_id"] == "f1"
    
    # Filter by search
    res = await client.get("/messages", params={"q": "target"})
    data = res.json()
    assert data["total"] == 1
    assert data["data"][0]["text"] == "target"
