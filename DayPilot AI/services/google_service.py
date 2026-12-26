"""
Google OAuth 2.0, Google Calendar API v3, and Gmail API v1 integration.

Uses standard-library urllib so there are zero extra runtime dependencies.
All tokens remain strictly on the server in SQLite (`oauth_tokens`).
"""

from __future__ import annotations

import base64
import email.utils
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from typing import Any, Optional

from database import (
    get_oauth_token,
    replace_emails_cache,
    replace_google_calendar_events,
    save_oauth_token,
)

GOOGLE_AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_ENDPOINT = "https://www.googleapis.com/oauth2/v2/userinfo"
GOOGLE_CALENDAR_BASE = "https://www.googleapis.com/calendar/v3"
GOOGLE_GMAIL_BASE = "https://gmail.googleapis.com/gmail/v1"

DEFAULT_GOOGLE_SCOPES = [
    "openid",
    "email",
    "profile",
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]


def _request_json(
    url: str,
    method: str = "GET",
    headers: Optional[dict[str, str]] = None,
    body_bytes: Optional[bytes] = None,
    timeout: int = 20,
) -> dict[str, Any]:
    req = urllib.request.Request(url, data=body_bytes, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        try:
            err_json = json.loads(err_body)
            detail = (
                err_json.get("error_description")
                or (
                    err_json.get("error", {}).get("message")
                    if isinstance(err_json.get("error"), dict)
                    else err_json.get("error")
                )
                or err_body
            )
        except Exception:
            detail = err_body or str(exc)
        raise RuntimeError(f"Google API HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Google API unreachable: {exc.reason}") from exc


def build_google_auth_url(creds: dict[str, Any], state: str) -> str:
    """Construct the Google OAuth 2.0 consent URL."""
    params = {
        "client_id": creds["google_client_id"],
        "redirect_uri": creds["google_redirect_uri"],
        "response_type": "code",
        "scope": " ".join(DEFAULT_GOOGLE_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{GOOGLE_AUTH_ENDPOINT}?{urllib.parse.urlencode(params)}"


def exchange_code_for_tokens(
    db_path: str, creds: dict[str, Any], code: str
) -> dict[str, Any]:
    """Exchange OAuth authorization code for access + refresh tokens and save profile."""
    form = urllib.parse.urlencode(
        {
            "code": code,
            "client_id": creds["google_client_id"],
            "client_secret": creds["google_client_secret"],
            "redirect_uri": creds["google_redirect_uri"],
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")

    token_data = _request_json(
        GOOGLE_TOKEN_ENDPOINT,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body_bytes=form,
    )

    access_token = token_data.get("access_token", "")
    refresh_token = token_data.get("refresh_token", "")
    expires_in = int(token_data.get("expires_in", 3600))
    expires_at = int(time.time()) + expires_in - 60
    scope = token_data.get("scope", " ".join(DEFAULT_GOOGLE_SCOPES))

    profile = {}
    if access_token:
        try:
            profile = _request_json(
                GOOGLE_USERINFO_ENDPOINT,
                headers={"Authorization": f"Bearer {access_token}"},
            )
        except Exception:
            profile = {}

    save_oauth_token(
        db_path,
        provider="google",
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=expires_at,
        scope=scope,
        account_email=profile.get("email", ""),
        account_name=profile.get("name", ""),
        account_picture=profile.get("picture", ""),
    )
    return {
        "email": profile.get("email", ""),
        "name": profile.get("name", ""),
        "scope": scope,
    }


def get_valid_access_token(db_path: str, creds: dict[str, Any]) -> str:
    """Return a valid Google access token, refreshing it if expired."""
    token_row = get_oauth_token(db_path, "google")
    if not token_row or not token_row.get("access_token"):
        raise RuntimeError("Google account is not connected.")

    now = int(time.time())
    if token_row.get("expires_at", 0) > now:
        return token_row["access_token"]

    refresh_token = token_row.get("refresh_token", "")
    if not refresh_token:
        raise RuntimeError("Google session expired. Please reconnect Google in Settings.")

    form = urllib.parse.urlencode(
        {
            "client_id": creds["google_client_id"],
            "client_secret": creds["google_client_secret"],
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
    ).encode("utf-8")

    refreshed = _request_json(
        GOOGLE_TOKEN_ENDPOINT,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body_bytes=form,
    )
    new_access = refreshed.get("access_token", "")
    expires_at = int(time.time()) + int(refreshed.get("expires_in", 3600)) - 60
    save_oauth_token(
        db_path,
        provider="google",
        access_token=new_access,
        refresh_token=refresh_token,
        expires_at=expires_at,
        scope=refreshed.get("scope", token_row.get("scope", "")),
        account_email=token_row.get("account_email", ""),
        account_name=token_row.get("account_name", ""),
        account_picture=token_row.get("account_picture", ""),
    )
    return new_access


def _parse_google_dt(dt_obj: dict[str, Any]) -> tuple[str, str]:
    """Convert Google Calendar start/end object into (YYYY-MM-DD, HH:MM)."""
    if "dateTime" in dt_obj:
        raw = dt_obj["dateTime"]
        # Handle trailing Z
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw).astimezone()
        return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M")
    if "date" in dt_obj:
        return dt_obj["date"], "09:00"
    today = datetime.now().strftime("%Y-%m-%d")
    return today, "09:00"


def sync_google_calendar(db_path: str, creds: dict[str, Any]) -> list[dict[str, Any]]:
    """Fetch upcoming Google Calendar events (-7 days to +30 days) and update local cache."""
    access_token = get_valid_access_token(db_path, creds)
    now = datetime.now(timezone.utc)
    time_min = (now - timedelta(days=7)).isoformat()
    time_max = (now + timedelta(days=30)).isoformat()

    params = urllib.parse.urlencode(
        {
            "singleEvents": "true",
            "orderBy": "startTime",
            "timeMin": time_min,
            "timeMax": time_max,
            "maxResults": 100,
        }
    )
    data = _request_json(
        f"{GOOGLE_CALENDAR_BASE}/calendars/primary/events?{params}",
        headers={"Authorization": f"Bearer {access_token}"},
    )

    normalized = []
    for item in data.get("items", []):
        if item.get("status") == "cancelled":
            continue
        start_date, start_time = _parse_google_dt(item.get("start", {}))
        end_date, end_time = _parse_google_dt(item.get("end", {}))
        if "date" in item.get("start", {}) and "dateTime" not in item.get("start", {}):
            start_time, end_time = "09:00", "17:00"
        elif end_date != start_date and end_time == "00:00":
            end_time = "23:59"

        attendees = [
            {
                "email": a.get("email", ""),
                "name": a.get("displayName") or a.get("email", ""),
                "status": a.get("responseStatus", "needsAction"),
            }
            for a in item.get("attendees", [])
            if a.get("email")
        ]
        normalized.append(
            {
                "external_id": item.get("id", ""),
                "title": item.get("summary") or "(Untitled Event)",
                "description": item.get("description") or "",
                "date": start_date,
                "start_time": start_time,
                "end_time": end_time,
                "location": item.get("location") or item.get("hangoutLink") or "",
                "attendees": attendees,
                "color": "indigo",
            }
        )

    replace_google_calendar_events(db_path, normalized)
    return normalized


def create_google_calendar_event(
    db_path: str, creds: dict[str, Any], event_data: dict[str, Any]
) -> dict[str, Any]:
    """Insert an event into the user's primary Google Calendar."""
    access_token = get_valid_access_token(db_path, creds)
    tz_offset = datetime.now().astimezone().strftime("%z")
    tz_iso = f"{tz_offset[:3]}:{tz_offset[3:]}" if len(tz_offset) == 5 else "+00:00"

    date_str = event_data["date"]
    start_iso = f"{date_str}T{event_data['start_time']}:00{tz_iso}"
    end_iso = f"{date_str}T{event_data['end_time']}:00{tz_iso}"

    payload = {
        "summary": event_data["title"],
        "description": event_data.get("description", ""),
        "location": event_data.get("location", ""),
        "start": {"dateTime": start_iso},
        "end": {"dateTime": end_iso},
    }
    return _request_json(
        f"{GOOGLE_CALENDAR_BASE}/calendars/primary/events",
        method="POST",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        body_bytes=json.dumps(payload).encode("utf-8"),
    )


def delete_google_calendar_event(
    db_path: str, creds: dict[str, Any], external_id: str
) -> None:
    """Delete an event from Google Calendar."""
    if not external_id:
        return
    access_token = get_valid_access_token(db_path, creds)
    req = urllib.request.Request(
        f"{GOOGLE_CALENDAR_BASE}/calendars/primary/events/{urllib.parse.quote(external_id)}",
        headers={"Authorization": f"Bearer {access_token}"},
        method="DELETE",
    )
    with urllib.request.urlopen(req, timeout=15):
        return


def _decode_b64url(data: str) -> str:
    if not data:
        return ""
    padded = data + "=" * ((4 - len(data) % 4) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")


def _extract_plain_body(payload: dict[str, Any]) -> str:
    if payload.get("mimeType") == "text/plain" and payload.get("body", {}).get("data"):
        return _decode_b64url(payload["body"]["data"])
    for part in payload.get("parts", []) or []:
        text = _extract_plain_body(part)
        if text:
            return text
    return ""


def sync_gmail_messages(
    db_path: str, creds: dict[str, Any], max_results: int = 15
) -> list[dict[str, Any]]:
    """Fetch recent inbox messages via Gmail API v1 and update local SQLite cache."""
    access_token = get_valid_access_token(db_path, creds)
    params = urllib.parse.urlencode({"maxResults": max_results, "labelIds": "INBOX"})
    listing = _request_json(
        f"{GOOGLE_GMAIL_BASE}/users/me/messages?{params}",
        headers={"Authorization": f"Bearer {access_token}"},
    )

    emails: list[dict[str, Any]] = []
    for item in listing.get("messages", [])[:max_results]:
        msg_id = item.get("id")
        if not msg_id:
            continue
        detail = _request_json(
            f"{GOOGLE_GMAIL_BASE}/users/me/messages/{msg_id}?format=full",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        headers_list = detail.get("payload", {}).get("headers", [])
        header_map = {
            h.get("name", "").lower(): h.get("value", "") for h in headers_list
        }
        labels = set(detail.get("labelIds", []))
        body_text = _extract_plain_body(detail.get("payload", {}))
        received_raw = header_map.get("date", "")
        try:
            parsed_dt = email.utils.parsedate_to_datetime(received_raw)
            received_fmt = parsed_dt.astimezone().strftime("%b %d, %I:%M %p")
        except Exception:
            received_fmt = received_raw[:22]

        emails.append(
            {
                "gmail_id": msg_id,
                "thread_id": detail.get("threadId", ""),
                "sender": header_map.get("from", "Unknown Sender"),
                "subject": header_map.get("subject", "(No Subject)"),
                "snippet": detail.get("snippet", ""),
                "body_preview": (body_text or detail.get("snippet", ""))[:1500],
                "received_at": received_fmt,
                "is_unread": "UNREAD" in labels,
                "is_important": "IMPORTANT" in labels or "STARRED" in labels,
                "ai_summary": "",
                "detected_deadline": "",
            }
        )

    replace_emails_cache(db_path, emails)
    return emails


def send_gmail_message(
    db_path: str, creds: dict[str, Any], to_addr: str, subject: str, body_text: str
) -> dict[str, Any]:
    """Send an email via Gmail API v1 after explicit user confirmation."""
    access_token = get_valid_access_token(db_path, creds)
    mime = MIMEText(body_text, "plain", "utf-8")
    mime["To"] = to_addr
    mime["Subject"] = subject
    raw_encoded = base64.urlsafe_b64encode(mime.as_bytes()).decode("ascii")

    return _request_json(
        f"{GOOGLE_GMAIL_BASE}/users/me/messages/send",
        method="POST",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        body_bytes=json.dumps({"raw": raw_encoded}).encode("utf-8"),
    )
