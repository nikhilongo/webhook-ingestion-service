from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy import select, func, desc, text as sql_text
from app.config import settings
from app.models import Base, MessageDB, WebhookPayload
from datetime import datetime
from typing import Optional, List

# Create async engine
# SQLite needs 4 slashes for absolute path on unix, but here we rely on the URL from config.
# Ensure connect_args checking for sqlite to handle threading if needed (though async_engine usually handles it).
engine = create_async_engine(
    settings.DATABASE_URL, 
    echo=(settings.LOG_LEVEL == "DEBUG"),
    connect_args={"check_same_thread": False} # Needed for SQLite
)

AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

async def get_db():
    async with AsyncSessionLocal() as session:
        yield session

async def insert_message(session: AsyncSession, payload: WebhookPayload) -> bool:
    """
    Inserts a message if it doesn't exist.
    Returns True if inserted, False if it was a duplicate (idempotent).
    """
    # Check existence
    stmt = select(MessageDB).where(MessageDB.message_id == payload.message_id)
    result = await session.execute(stmt)
    existing = result.scalar_one_or_none()
    
    if existing:
        return False
    
    new_message = MessageDB(
        message_id=payload.message_id,
        from_msisdn=payload.from_,
        to_msisdn=payload.to,
        ts=payload.ts,
        text=payload.text
    )
    session.add(new_message)
    # We await commit in the caller or here. 
    # For idempotency logic, better to commit here to catch IntegrityError if race condition, 
    # but we already did a select.
    # To be strictly idempotent with race conditions, we should try/except IntegrityError.
    
    try:
        await session.commit()
        return True
    except Exception:
        await session.rollback()
        # Double check if it was a constraint violation (race condition)
        # In a real heavy production check specific generic or sqlite exceptions.
        # simpler check again
        existing_check = await session.execute(select(MessageDB).where(MessageDB.message_id == payload.message_id))
        if existing_check.scalar_one_or_none():
            return False
        raise

async def get_messages(
    session: AsyncSession, 
    limit: int, 
    offset: int, 
    filter_from: Optional[str] = None,
    filter_since: Optional[datetime] = None,
    filter_q: Optional[str] = None
) -> dict:
    query = select(MessageDB)
    
    if filter_from:
        query = query.where(MessageDB.from_msisdn == filter_from)
    
    if filter_since:
        query = query.where(MessageDB.ts >= filter_since)
        
    if filter_q:
        # case-insensitive search
        query = query.where(MessageDB.text.ilike(f"%{filter_q}%"))
        
    # Get total count first
    # This is efficient enough for sqlite. For postgres strict count is slow but ok for this.
    count_query = select(func.count()).select_from(query.subquery())
    total_res = await session.execute(count_query)
    total = total_res.scalar_one()

    # Ordering: ts ASC, message_id ASC
    query = query.order_by(MessageDB.ts.asc(), MessageDB.message_id.asc())
    query = query.limit(limit).offset(offset)
    
    result = await session.execute(query)
    messages = result.scalars().all()
    
    return {
        "data": [
            {
                "message_id": m.message_id,
                "from": m.from_msisdn,
                "to": m.to_msisdn,
                "ts": m.ts,
                "text": m.text
            } for m in messages
        ],
        "total": total,
        "limit": limit,
        "offset": offset
    }

async def get_stats_data(session: AsyncSession) -> dict:
    # Aggregations
    # 1. Total messages
    total_res = await session.execute(select(func.count(MessageDB.message_id)))
    total_messages = total_res.scalar_one()
    
    # 2. Senders count
    senders_res = await session.execute(select(func.count(func.distinct(MessageDB.from_msisdn))))
    senders_count = senders_res.scalar_one()
    
    # 3. Messages per sender (top 10)
    # Group by from_msisdn, count, order by count desc
    stmt = (
        select(MessageDB.from_msisdn, func.count(MessageDB.message_id).label("count"))
        .group_by(MessageDB.from_msisdn)
        .order_by(desc("count"))
        .limit(10)
    )
    top_senders_res = await session.execute(stmt)
    messages_per_sender = [{"from": row[0], "count": row[1]} for row in top_senders_res.all()]
    
    # 4. First and Last message ts
    min_max_stmt = select(func.min(MessageDB.ts), func.max(MessageDB.ts))
    min_max_res = await session.execute(min_max_stmt)
    first_ts, last_ts = min_max_res.one()
    
    return {
        "total_messages": total_messages,
        "senders_count": senders_count,
        "messages_per_sender": messages_per_sender,
        "first_message_ts": first_ts, # Pydantic will serialize this to ISO
        "last_message_ts": last_ts
    }
