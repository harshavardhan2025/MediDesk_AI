from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parent.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "MediDesk Hospital Management & AI Platform"
    ENVIRONMENT: str = "development"
    DATABASE_URL: str = "sqlite:///./medidesk.db"
    JWT_SECRET_KEY: str = "medidesk-dev-secret-change-in-production-32bytes"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720
    REQUIRE_ADMIN_AUTH: bool = False
    ADMIN_LOGIN_ID: str = "9866963013"
    ADMIN_LOGIN_PASSWORD: str = "9866"
    TIMEZONE: str = "Asia/Kolkata"
    ENCRYPTION_KEY: str = ""  # Optional base64 Fernet key; auto-derived from JWT_SECRET_KEY if empty

    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-20b"
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_BOT_USERNAME: str = "MediDesk_bot"
    TELEGRAM_MODE: str = "auto"  # auto | polling | webhook | off
    TELEGRAM_WEBHOOK_SECRET: str = ""

    UPLOAD_DIR: str = str(Path(__file__).resolve().parent.parent / "uploads")
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    return settings
