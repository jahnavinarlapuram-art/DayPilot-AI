"""
Configuration module for DayPilot AI.

Reads settings safely from environment variables (`.env` if present) and
server-side SQLite settings so API keys and OAuth secrets remain strictly on
the server and are never exposed to frontend code.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

from database import get_oauth_token, get_public_preferences, get_setting

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    """Base application configuration."""

    APP_NAME = "DayPilot"
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-in-production")

    DATABASE_PATH = str(
        BASE_DIR / os.environ.get("DATABASE_PATH", "instance/daypilot.db")
    )

    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
    OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
    OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

    OLLAMA_URL = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
    OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")

    GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
    GOOGLE_REDIRECT_URI = os.environ.get(
        "GOOGLE_REDIRECT_URI", "http://127.0.0.1:5000/auth/google/callback"
    )

    @classmethod
    def get_secret(cls, key: str, env_fallback: str = "") -> str:
        """Read a secret from environment first, falling back to server-side DB settings."""
        env_val = os.environ.get(key, "").strip()
        if env_val:
            return env_val
        try:
            db_val = get_setting(cls.DATABASE_PATH, key, "").strip()
            if db_val:
                return db_val
        except Exception:
            pass
        return env_fallback.strip()

    @classmethod
    def get_runtime_credentials(cls) -> dict:
        """Return server-only credentials (never serialize directly to templates/JSON)."""
        prefs = get_public_preferences(cls.DATABASE_PATH)
        ollama_url = prefs.get("ollama_url") or cls.OLLAMA_URL
        if ollama_url and not ollama_url.startswith("http"):
            ollama_url = f"http://{ollama_url}"
        return {
            "openai_api_key": cls.get_secret("OPENAI_API_KEY", cls.OPENAI_API_KEY),
            "openai_base_url": cls.get_secret("OPENAI_BASE_URL", cls.OPENAI_BASE_URL),
            "openai_model": prefs.get("openai_model") or cls.OPENAI_MODEL,
            "gemini_api_key": cls.get_secret("GEMINI_API_KEY", cls.GEMINI_API_KEY),
            "gemini_model": prefs.get("gemini_model") or cls.GEMINI_MODEL,
            "ollama_url": ollama_url.rstrip("/"),
            "ollama_model": prefs.get("ollama_model") or cls.OLLAMA_MODEL,
            "llm_provider": prefs.get("llm_provider") or "auto",
            "google_client_id": cls.get_secret("GOOGLE_CLIENT_ID", cls.GOOGLE_CLIENT_ID),
            "google_client_secret": cls.get_secret(
                "GOOGLE_CLIENT_SECRET", cls.GOOGLE_CLIENT_SECRET
            ),
            "google_redirect_uri": cls.get_secret(
                "GOOGLE_REDIRECT_URI", cls.GOOGLE_REDIRECT_URI
            ),
        }

    @classmethod
    def integration_status(cls) -> dict:
        """Return accurate, non-secret integration connection status for UI rendering."""
        creds = cls.get_runtime_credentials()
        google_token = None
        try:
            google_token = get_oauth_token(cls.DATABASE_PATH, "google")
        except Exception:
            google_token = None

        google_oauth_configured = bool(
            creds["google_client_id"] and creds["google_client_secret"]
        )
        scopes = (google_token or {}).get("scope", "")
        has_google_token = bool(google_token and google_token.get("access_token"))
        calendar_connected = has_google_token and (
            "calendar" in scopes or scopes == ""
        )
        gmail_connected = has_google_token and ("gmail" in scopes)

        openai_configured = bool(creds["openai_api_key"])
        gemini_configured = bool(creds["gemini_api_key"])
        llm_configured = openai_configured or gemini_configured

        active_llm_label = "Not Configured"
        if creds["llm_provider"] == "openai" and openai_configured:
            active_llm_label = f"OpenAI ({creds['openai_model']})"
        elif creds["llm_provider"] == "gemini" and gemini_configured:
            active_llm_label = f"Gemini ({creds['gemini_model']})"
        elif creds["llm_provider"] == "ollama":
            active_llm_label = f"Ollama ({creds['ollama_model']})"
        elif openai_configured:
            active_llm_label = f"OpenAI ({creds['openai_model']})"
        elif gemini_configured:
            active_llm_label = f"Gemini ({creds['gemini_model']})"

        account_email = (google_token or {}).get("account_email", "")
        account_name = (google_token or {}).get("account_name", "")
        account_picture = (google_token or {}).get("account_picture", "")

        return {
            "llm": {
                "name": "AI Language Model",
                "connected": llm_configured,
                "configured": llm_configured,
                "provider": creds["llm_provider"],
                "active_label": active_llm_label,
                "openai_configured": openai_configured,
                "gemini_configured": gemini_configured,
                "description": "Natural-language daily planning, prioritization, and email triage.",
            },
            "google_calendar": {
                "name": "Google Calendar",
                "connected": calendar_connected,
                "configured": google_oauth_configured,
                "account_email": account_email if calendar_connected else "",
                "account_name": account_name if calendar_connected else "",
                "account_picture": account_picture if calendar_connected else "",
                "description": "Two-way OAuth sync for schedule events and free-time discovery.",
            },
            "gmail": {
                "name": "Gmail",
                "connected": gmail_connected,
                "configured": google_oauth_configured,
                "account_email": account_email if gmail_connected else "",
                "account_name": account_name if gmail_connected else "",
                "account_picture": account_picture if gmail_connected else "",
                "description": "Inbox triage, thread summaries, deadline extraction, and confirmed replies.",
            },
            "database": {
                "name": "Local Workspace",
                "connected": True,
                "configured": True,
                "description": "Encrypted-at-rest local SQLite persistence for tasks, notes, and history.",
            },
        }
