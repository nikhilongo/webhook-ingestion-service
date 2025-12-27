import pytest
import json
import hmac
import hashlib
from app.config import settings

SECRET = settings.WEBHOOK_SECRET

async def insert_msg(client, mid, sender, ts):
    payload = {
        "message_id": mid,
        "from": sender,
        "to": "+000",
        "ts": ts,
        "text": "stats"
    }
    body = json.dumps(payload)
    sig = hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
    await client.post("/webhook", content=body, headers={"X-Signature": sig, "Content-Type": "application/json"})

@pytest.mark.asyncio
async def test_stats_endpoint(client):
    # Insert Data
    # 2 messages from +1, 1 from +2
    await insert_msg(client, "s1", "+1", "2025-03-01T10:00:00Z")
    await insert_msg(client, "s2", "+1", "2025-03-01T11:00:00Z")
    await insert_msg(client, "s3", "+2", "2025-03-02T10:00:00Z")
    
    res = await client.get("/stats")
    assert res.status_code == 200
    stats = res.json()
    
    assert stats["total_messages"] == 3
    assert stats["senders_count"] == 2
    
    # Top senders: +1 should be first with 2
    assert stats["messages_per_sender"][0]["from"] == "+1"
    assert stats["messages_per_sender"][0]["count"] == 2
    
    assert stats["messages_per_sender"][1]["from"] == "+2"
    assert stats["messages_per_sender"][1]["count"] == 1
    
    assert stats["first_message_ts"].startswith("2025-03-01")
    assert stats["last_message_ts"].startswith("2025-03-02")
