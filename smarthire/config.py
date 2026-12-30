"""Application settings.

NFR-02: secrets (API keys, SMTP password, SECRET_KEY) are read from environment
variables or a local .env file, never written in source code.
"""

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"

load_dotenv(BASE_DIR / ".env")

DEFAULT_SECRET = "dev-only-change-me"


def _bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def load_config() -> dict:
    """Build the config dict fresh each time so tests can change the environment."""
    environment = os.getenv("ENVIRONMENT", "development")
    max_mb = _int("MAX_RESUME_MB", 5)
    return {
        "ENVIRONMENT": environment,
        "SECRET_KEY": os.getenv("SECRET_KEY", DEFAULT_SECRET),
        "DATABASE": os.getenv("DATABASE_PATH", str(INSTANCE_DIR / "smarthire.db")),
        "UPLOAD_FOLDER": os.getenv("UPLOAD_FOLDER", str(INSTANCE_DIR / "uploads")),
        "APP_URL": os.getenv("APP_URL", "http://127.0.0.1:5000").rstrip("/"),
        # Uploads (FR-15). Flask refuses bodies above MAX_CONTENT_LENGTH before reading them.
        "MAX_RESUME_MB": max_mb,
        "MAX_CONTENT_LENGTH": (max_mb + 1) * 1024 * 1024,
        # Sessions (NFR-02)
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": environment == "production",
        "PERMANENT_SESSION_LIFETIME": timedelta(hours=8),
        "CSRF_ENABLED": True,
        "LOGIN_ATTEMPTS_PER_MINUTE": _int("LOGIN_ATTEMPTS_PER_MINUTE", 5),
        "PASSWORD_RESET_MINUTES": 30,
        # AI providers (NFR-05: primary, then fallback)
        "AI_PRIMARY": os.getenv("AI_PRIMARY", "gemini"),
        "AI_FALLBACK": os.getenv("AI_FALLBACK", "groq"),
        "GEMINI_API_KEY": os.getenv("GEMINI_API_KEY", ""),
        "GEMINI_MODEL": os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        "GROQ_API_KEY": os.getenv("GROQ_API_KEY", ""),
        "GROQ_MODEL": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
        "OLLAMA_BASE_URL": os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        "OLLAMA_MODEL": os.getenv("OLLAMA_MODEL", "llama3.1"),
        "AI_TIMEOUT_SECONDS": _int("AI_TIMEOUT_SECONDS", 30),
        "AI_MAX_RETRIES": _int("AI_MAX_RETRIES", 2),
        "MAX_ANALYSIS_ATTEMPTS": 5,
        # OCR for scanned PDFs: Gemini reads the PDF first; Tesseract on the server is the fallback.
        "OCR_ENABLED": _bool("OCR_ENABLED", True),
        "OCR_MAX_PAGES": _int("OCR_MAX_PAGES", 3),
        "TESSERACT_CMD": os.getenv("TESSERACT_CMD", ""),
        # "thread": analyse in a background thread (local PC).
        # "sync": analyse during the request (PythonAnywhere free tier, no background threads).
        "ANALYSIS_MODE": os.getenv("ANALYSIS_MODE", "thread"),
        # Email (FR-11, FR-12)
        "EMAIL_ENABLED": _bool("EMAIL_ENABLED", False),
        "SMTP_HOST": os.getenv("SMTP_HOST", "smtp.gmail.com"),
        "SMTP_PORT": _int("SMTP_PORT", 587),
        "SMTP_USER": os.getenv("SMTP_USER", ""),
        "SMTP_PASSWORD": os.getenv("SMTP_PASSWORD", ""),
        "EMAIL_FROM": os.getenv("EMAIL_FROM", "SmartHire <noreply@smarthire.local>"),
        # Scheduler (FR-12). On PythonAnywhere use the daily scheduled task instead.
        "ENABLE_SCHEDULER": _bool("ENABLE_SCHEDULER", False),
        "SUMMARY_HOUR": _int("SUMMARY_HOUR", 8),
        "TIMEZONE": os.getenv("TIMEZONE", "Asia/Karachi"),
        "PAGE_SIZE": 25,
    }
