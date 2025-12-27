import os
from pydantic_settings import BaseSettings
from pydantic import Field

class Settings(BaseSettings):
    DATABASE_URL: str = Field(..., description="Database URL, e.g. sqlite:////data/app.db")
    WEBHOOK_SECRET: str = Field(..., description="Secret for HMAC verification")
    LOG_LEVEL: str = Field("INFO", description="Logging level")

    class Config:
        env_file = ".env"
        case_sensitive = True

settings = Settings()
