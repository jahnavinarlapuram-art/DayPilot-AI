"""
Configuration module for DayPilot AI.

Reads settings safely from environment variables (and `.env` if present)
so that API keys and OAuth secrets are never hardcoded in source code.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Base directory of the project
BASE_DIR = Path(__file__).resolve().parent

# Load variables from .env file into the environment if it exists
load_dotenv(BASE_DIR / ".env")


class Config:
    """Base application configuration."""

    APP_NAME = "DayPilot AI"

    # Flask secret key for sessions (reads from environment, falls back for local dev only)
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-in-production")

    # SQLite database location
    DATABASE_PATH = str(
        BASE_DIR / os.environ.get("DATABASE_PATH", "instance/daypilot.db")
    )

    # Integration credentials (checked safely without exposing values)
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
    GOOGLE_REDIRECT_URI = os.environ.get(
        "GOOGLE_REDIRECT_URI", "http://127.0.0.1:5000/auth/google/callback"
    )

    @classmethod
    def integration_status(cls) -> dict:
        """
        Return high-level connection readiness for each integration.
        In Phase 1, external integrations are intentionally not connected yet.
        """
        return {
            "gemini": {
                "name": "Gemini API",
                "connected": bool(cls.GEMINI_API_KEY),
                "configured": bool(cls.GEMINI_API_KEY),
                "phase": "Phase 2",
                "description": "Natural language planning, task organization, and proposed actions.",
            },
            "google_calendar": {
                "name": "Google Calendar API",
                "connected": bool(cls.GOOGLE_CLIENT_ID and cls.GOOGLE_CLIENT_SECRET),
                "configured": bool(cls.GOOGLE_CLIENT_ID and cls.GOOGLE_CLIENT_SECRET),
                "phase": "Phase 3",
                "description": "Sync daily schedules, events, and free time slots.",
            },
            "gmail": {
                "name": "Gmail API",
                "connected": bool(cls.GOOGLE_CLIENT_ID and cls.GOOGLE_CLIENT_SECRET),
                "configured": bool(cls.GOOGLE_CLIENT_ID and cls.GOOGLE_CLIENT_SECRET),
                "phase": "Phase 3",
                "description": "Read important emails, summaries, and detected deadlines.",
            },
            "database": {
                "name": "SQLite Database",
                "connected": True,
                "configured": True,
                "phase": "Phase 1",
                "description": "Local storage foundation initialized for tasks and app state.",
            },
        }
