from datetime import datetime
from typing import Optional
from sqlalchemy import String, DateTime, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.sql import func
from pydantic import BaseModel, Field, validator

# --- SQLAlchemy Models ---
class Base(DeclarativeBase):
    pass

class MessageDB(Base):
    __tablename__ = "messages"

    message_id: Mapped[str] = mapped_column(String, primary_key=True)
    from_msisdn: Mapped[str] = mapped_column(String, nullable=False)
    to_msisdn: Mapped[str] = mapped_column(String, nullable=False)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

# --- Pydantic Schemas ---

class WebhookPayload(BaseModel):
    message_id: str = Field(..., min_length=1)
    from_: str = Field(..., alias="from", pattern=r"^\+\d+$")
    to: str = Field(..., pattern=r"^\+\d+$")
    ts: datetime
    text: Optional[str] = Field(None, max_length=4096)

    class Config:
        populate_by_name = True

class MessageResponse(BaseModel):
    message_id: str
    from_: str = Field(..., alias="from")
    to: str
    ts: datetime
    text: Optional[str]

    class Config:
        populate_by_name = True

class PaginatedMessages(BaseModel):
    data: list[MessageResponse]
    total: int
    limit: int
    offset: int
