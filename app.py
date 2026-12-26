from flask import Flask, render_template, request, jsonify, redirect, session, url_for
from werkzeug.security import generate_password_hash, check_password_hash
from google import genai
from google.genai import types
from dotenv import load_dotenv
from datetime import datetime, timezone, timedelta
import json
import os
import secrets
import time
from urllib.parse import urlencode

import requests as http_requests
import re
from urllib.parse import urlencode

from config import Config
from database import (
    init_db,
    get_all_tasks,
    get_task_stats,
    create_task,
    update_task,
    delete_task,
    get_proposed_actions,
    create_proposed_action,
    resolve_proposed_action,
    get_all_events,
    create_event,
    delete_event,
    get_chat_history,
    has_archived_chat_history,
    restore_chat_history,
    add_chat_message,
    clear_chat_history,
    get_all_emails,
    create_user,
    get_user_by_email,
    get_user_by_id,
    update_user_profile,
    update_user_password,
    get_user_settings,
    update_user_settings,
    delete_user_account,
)

load_dotenv()

app = Flask(__name__)
app.config.from_object(Config)
app.secret_key = Config.SECRET_KEY

# Initialize SQLite database
init_db(Config.DATABASE_PATH)


@app.template_filter("time12h")
def format_time_12h(value: str) -> str:
    """Convert 'HH:MM' 24-hour time string to 'hh:mm AM/PM' for display."""
    if not value or not isinstance(value, str):
        return value or ""
    parts = value.strip().split(":")
    if len(parts) < 2:
        return value
    try:
        hour = int(parts[0])
        minute = int(parts[1])
        period = "AM" if hour < 12 else "PM"
        hour_12 = hour % 12 or 12
        return f"{hour_12:02d}:{minute:02d} {period}"
    except ValueError:
        return value


@app.context_processor
def inject_globals():
    integrations = Config.integration_status()
    if session.get("google_token"):
        integrations["google_calendar"]["connected"] = True
        if "gmail" in integrations:
            integrations["gmail"]["connected"] = True
    return {"integrations": integrations, "current_user": session.get("user")}

# Gemini API configuration
api_key = os.getenv("GEMINI_API_KEY", "").strip()
client = genai.Client(api_key=api_key) if api_key else None
chat = None

if client:
    chat = client.chats.create(
        model="gemini-3.5-flash-lite",
        config=types.GenerateContentConfig(
            system_instruction="""
            You are DayPilot AI, a smart personal productivity assistant.
            Keep every reply short, clear, and to the point—give only the
            essential information the user needs. Use brief bullet points
            for steps or lists, and avoid long paragraphs or filler text.

            When the user asks to plan their day or organize tasks:
            - You will be given today's exact date, current time, and their real pending tasks and calendar events from SQLite.
            - ALWAYS use today's exact date provided in [Context: ...] for any event_date. NEVER use old or hardcoded dates like 2023-10-27.
            - NEVER assume a working start time (like 06:00-07:00) if the user has not told you their available hours. Ask for their available hours first if not provided.
            - NEVER invent generic task names like "High Priority Task". Always use the exact task titles from the provided pending tasks list.
            - Estimate durations realistically based on each task (do not force every task into 1 hour) and mark estimates as (estimated).
            - Include short breaks and avoid overlapping time slots.
            - ALWAYS display all times in your replies and action summaries in 12-hour format with AM/PM (e.g., 09:00 AM, 12:00 PM, 06:45 PM), never 24-hour format.
            - Only when you have their availability and are generating a concrete schedule, include a ```json_actions``` code block (keep payload start_time/end_time in HH:MM 24-hour format for storage):
              ```json_actions
              [{"action_type": "create_event", "summary": "Task Title (09:00 AM - 10:30 AM)", "payload": {"title": "Exact Task Title", "event_date": "YYYY-MM-DD", "start_time": "09:00", "end_time": "10:30", "category": "focus"}}]
              ```
            """
        ),
    )


# ---------------------------------------------------------------------------
# Page Routes
# ---------------------------------------------------------------------------

@app.route("/")
def home():
    ist_hour = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).hour
    if 5 <= ist_hour < 12:
        greeting = "Good morning"
    elif 12 <= ist_hour < 17:
        greeting = "Good afternoon"
    elif 17 <= ist_hour < 21:
        greeting = "Good evening"
    else:
        greeting = "Good night"

    stats = get_task_stats(Config.DATABASE_PATH)
    uid = (session.get("user") or {}).get("id", 0)
    tasks = get_all_tasks(Config.DATABASE_PATH, user_id=uid)[:5]
    uid = (session.get("user") or {}).get("id", 0)
    events = get_all_events(Config.DATABASE_PATH, user_id=uid)[:5]
    return render_template(
        "dashboard.html",
        active_page="dashboard",
        greeting=greeting,
        task_stats=stats,
        stats=stats,
        tasks=tasks,
        events=events,
        google_connected=bool(session.get("google_token")),
    )


@app.route("/assistant")
def assistant():
    history = get_chat_history(Config.DATABASE_PATH)
    return render_template(
        "assistant.html",
        active_page="assistant",
        history=history,
    )


@app.route("/calendar")
def calendar():
    uid = (session.get("user") or {}).get("id", 0)
    events = get_all_events(Config.DATABASE_PATH, user_id=uid)
    return render_template(
        "calendar.html",
        active_page="calendar",
        events=events,
        google_connected=bool(session.get("google_token")),
    )


@app.route("/tasks")
def tasks():
    return render_template("tasks.html", active_page="tasks")


@app.route("/emails")
def emails():
    email_list = get_all_emails(Config.DATABASE_PATH)
    return render_template(
        "emails.html",
        active_page="emails",
        emails=email_list,
        google_connected=bool(session.get("google_token")),
    )


@app.route("/settings")
def settings():
    user_session = session.get("user")
    user_profile = get_user_by_id(Config.DATABASE_PATH, user_session["id"]) if user_session else None
    settings_uid = user_session["id"] if user_session else 0
    user_prefs = get_user_settings(Config.DATABASE_PATH, settings_uid)
    return render_template(
        "settings.html",
        active_page="settings",
        user_profile=user_profile,
        user_prefs=user_prefs,
        gemini_configured=bool(api_key),
        google_connected=bool(session.get("google_token")),
    )


# ---------------------------------------------------------------------------
# Tasks API
# ---------------------------------------------------------------------------

@app.route("/api/tasks", methods=["GET"])
def api_get_tasks():
    priority = request.args.get("priority")
    uid = (session.get("user") or {}).get("id", 0)
    all_tasks = get_all_tasks(Config.DATABASE_PATH, priority=priority, user_id=uid)
    stats = get_task_stats(Config.DATABASE_PATH)
    return jsonify({"tasks": all_tasks, "stats": stats})


@app.route("/api/tasks", methods=["POST"])
def api_create_task():
    data = request.get_json(silent=True) or {}
    uid = (session.get("user") or {}).get("id", 0)
    try:
        task = create_task(
            Config.DATABASE_PATH,
            title=data.get("title", ""),
            description=data.get("description", ""),
            status=data.get("status", "todo"),
            priority=data.get("priority", "medium"),
            deadline=data.get("deadline", ""),
            user_id=uid,
        )
        return jsonify({"task": task}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/emails/analyze", methods=["POST"])
def api_analyze_emails():
    if not chat:
        return jsonify({"error": "Gemini API is not configured."}), 400
    data = request.get_json(silent=True) or {}
    emails = (data.get("emails") or [])[:10]
    if not emails:
        return jsonify({"summaries": [], "deadlines": []})
    compact = [
        {"subject": e.get("subject", ""), "sender": e.get("sender", ""), "snippet": e.get("snippet", "")}
        for e in emails
    ]
    prompt = (
        "Group these emails into 2-4 high-level topic digests (do NOT just repeat each email subject) "
        "and extract any deadlines. Respond ONLY with valid JSON: "
        '{"summaries": [{"subject": str, "summary": str}], '
        '"deadlines": [{"title": str, "due": str, "source_subject": str}]}.\n'
        f"Emails: {json.dumps(compact)}"
    )
    try:
        res = chat.send_message(prompt)
        raw = res.text.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
        parsed = json.loads(raw)
        return jsonify({
            "summaries": parsed.get("summaries", []),
            "deadlines": parsed.get("deadlines", []),
        })
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/tasks/<int:task_id>", methods=["PATCH", "PUT"])
def api_update_task(task_id: int):
    data = request.get_json(silent=True) or {}
    try:
        updated = update_task(Config.DATABASE_PATH, task_id, data)
        if not updated:
            return jsonify({"error": "Task not found."}), 404
        return jsonify({"task": updated})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/tasks/<int:task_id>", methods=["DELETE"])
def api_delete_task(task_id: int):
    deleted = delete_task(Config.DATABASE_PATH, task_id)
    if not deleted:
        return jsonify({"error": "Task not found."}), 404
    return jsonify({"deleted": True})


# ---------------------------------------------------------------------------
# Calendar Events API
# ---------------------------------------------------------------------------

@app.route("/api/calendar/status", methods=["GET"])
def api_calendar_status():
    token_data = _get_google_token()
    access_token = token_data.get("access_token")
    if not access_token:
        return jsonify({"connected": False, "email": None})
    email = token_data.get("email")
    if not email:
        try:
            u_resp = http_requests.get(
                "https://www.googleapis.com/oauth2/v2/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=10,
            )
            if u_resp.ok:
                email = u_resp.json().get("email")
                token_data["email"] = email
                _save_google_token(token_data)
        except Exception:
            pass
    return jsonify({"connected": True, "email": email})


@app.route("/api/events", methods=["GET"])
def api_get_events():
    uid = (session.get("user") or {}).get("id", 0)
    events = get_all_events(Config.DATABASE_PATH, user_id=uid)
    token_data = _get_google_token()
    access_token = token_data.get("access_token")
    if access_token:
        headers = {"Authorization": f"Bearer {access_token}"}
        params = {
            "maxResults": 100,
            "singleEvents": "true",
            "orderBy": "startTime",
            "timeZone": "Asia/Kolkata",
        }
        g_resp = http_requests.get(
            "https://www.googleapis.com/calendar/v3/calendars/primary/events",
            headers=headers,
            params=params,
            timeout=15,
        )
        if g_resp.ok:
            seen_keys = set()
            google_events = []
            for item in g_resp.json().get("items", []):
                eid = item.get("id")
                start_obj = item.get("start", {})
                end_obj = item.get("end", {})
                is_all_day = "date" in start_obj and "dateTime" not in start_obj
                start_raw = start_obj.get("dateTime") or start_obj.get("date", "")
                end_raw = end_obj.get("dateTime") or end_obj.get("date", "")
                ev_date = start_raw[:10] if len(start_raw) >= 10 else ""
                start_t = "00:00" if is_all_day else (start_raw[11:16] if "T" in start_raw else "09:00")
                end_t = "23:59" if is_all_day else (end_raw[11:16] if "T" in end_raw else "10:00")
                title = item.get("summary", "(No Title)")
                key = (eid or "", title.strip().lower(), ev_date, start_t)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                google_events.append({
                    "id": eid,
                    "title": title,
                    "description": item.get("description", ""),
                    "location": item.get("location", ""),
                    "event_date": ev_date,
                    "start_time": start_t,
                    "end_time": end_t,
                    "all_day": is_all_day,
                    "category": "google",
                    "source": "google",
                })
            google_sigs = {(g["title"].strip().lower(), g["event_date"], g["start_time"]) for g in google_events}
            local_only = [
                ev for ev in events
                if (str(ev.get("title", "")).strip().lower(), ev.get("event_date", ""), ev.get("start_time", "")) not in google_sigs
            ]
            events = local_only + google_events
    return jsonify({"events": events})


@app.route("/api/events/<event_id>", methods=["PUT", "DELETE"])
def api_modify_event(event_id: str):
    token_data = _get_google_token()
    access_token = token_data.get("access_token")
    if not access_token:
        return jsonify({"error": "Google Calendar is not connected."}), 401
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    if request.method == "DELETE":
        d_resp = http_requests.delete(
            f"https://www.googleapis.com/calendar/v3/calendars/primary/events/{event_id}",
            headers=headers,
            timeout=15,
        )
        if not d_resp.ok and d_resp.status_code != 204:
            return jsonify({"error": f"Failed to delete event ({d_resp.status_code})."}), d_resp.status_code
        return jsonify({"deleted": True, "id": event_id})

    data = request.get_json(silent=True) or {}
    ev_date = data.get("event_date", "")
    start_t = data.get("start_time", "09:00")
    end_t = data.get("end_time", "10:00")
    all_day = bool(data.get("all_day", False))
    body = {
        "summary": data.get("title", "Untitled Event"),
        "description": data.get("description", ""),
        "location": data.get("location", ""),
    }
    if all_day:
        body["start"] = {"date": ev_date}
        body["end"] = {"date": ev_date}
    else:
        body["start"] = {"dateTime": f"{ev_date}T{start_t}:00+05:30", "timeZone": "Asia/Kolkata"}
        body["end"] = {"dateTime": f"{ev_date}T{end_t}:00+05:30", "timeZone": "Asia/Kolkata"}
    u_resp = http_requests.patch(
        f"https://www.googleapis.com/calendar/v3/calendars/primary/events/{event_id}",
        headers=headers,
        json=body,
        timeout=15,
    )
    if not u_resp.ok:
        return jsonify({"error": f"Failed to update event ({u_resp.status_code}): {u_resp.text[:200]}"}), u_resp.status_code
    return jsonify({"event": u_resp.json()})


@app.route("/api/events", methods=["POST"])
def api_create_event():
    data = request.get_json(silent=True) or {}
    try:
        event = create_event(
            Config.DATABASE_PATH,
            title=data.get("title", ""),
            event_date=data.get("event_date", ""),
            start_time=data.get("start_time", ""),
            end_time=data.get("end_time", ""),
            category=data.get("category", "general"),
            description=data.get("description", ""),
        )
        return jsonify({"event": event}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/events/<int:event_id>", methods=["DELETE"])
def api_delete_event(event_id: int):
    deleted = delete_event(Config.DATABASE_PATH, event_id)
    if not deleted:
        return jsonify({"error": "Event not found."}), 404
    return jsonify({"deleted": True})


# ---------------------------------------------------------------------------
# Dashboard & Emails API
# ---------------------------------------------------------------------------

@app.route("/api/dashboard", methods=["GET"])
def api_dashboard():
    stats = get_task_stats(Config.DATABASE_PATH)
    recent_tasks = get_all_tasks(Config.DATABASE_PATH)[:5]
    upcoming_events = get_all_events(Config.DATABASE_PATH)[:5]
    return jsonify({
        "stats": stats,
        "recent_tasks": recent_tasks,
        "upcoming_events": upcoming_events,
        "gemini_configured": bool(api_key),
        "google_connected": bool(session.get("google_token")),
    })


def _google_token_path() -> str:
    uid = (session.get("user") or {}).get("id", 0)
    return os.path.join(os.path.dirname(Config.DATABASE_PATH), f"google_token_{uid}.json")


def _get_google_token() -> dict:
    tok = session.get("google_token")
    if not (tok and tok.get("access_token")):
        path = _google_token_path()
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    tok = json.load(f)
                session["google_token"] = tok
            except Exception:
                return {}
    if not tok or not tok.get("access_token"):
        return {}
    if time.time() >= tok.get("expires_at", 0) - 60 and tok.get("refresh_token"):
        try:
            r = http_requests.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": Config.GOOGLE_CLIENT_ID,
                    "client_secret": Config.GOOGLE_CLIENT_SECRET,
                    "refresh_token": tok["refresh_token"],
                    "grant_type": "refresh_token",
                },
                timeout=15,
            )
            if r.ok:
                refreshed = r.json()
                tok["access_token"] = refreshed["access_token"]
                tok["expires_at"] = time.time() + refreshed.get("expires_in", 3600)
                _save_google_token(tok)
        except Exception:
            pass
    return tok


def _save_google_token(token_data: dict) -> None:
    if "expires_at" not in token_data and "expires_in" in token_data:
        token_data["expires_at"] = time.time() + token_data["expires_in"]
    session["google_token"] = token_data
    try:
        os.makedirs(os.path.dirname(_google_token_path()), exist_ok=True)
        with open(_google_token_path(), "w", encoding="utf-8") as f:
            json.dump(token_data, f)
    except Exception:
        pass


@app.route("/api/emails", methods=["GET"])
def api_emails():
    token_data = _get_google_token()
    access_token = token_data.get("access_token")
    emails = get_all_emails(Config.DATABASE_PATH)
    gmail_error = None
    if access_token and not emails:
        headers = {"Authorization": f"Bearer {access_token}"}
        list_resp = http_requests.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages?maxResults=10",
            headers=headers,
            timeout=15,
        )
        if not list_resp.ok:
            gmail_error = f"Gmail API error ({list_resp.status_code}): {list_resp.text[:200]}"
        elif list_resp.ok:
            for m in list_resp.json().get("messages", []):
                m_resp = http_requests.get(
                    f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{m['id']}?format=metadata&metadataHeaders=From&metadataHeaders=Subject&metadataHeaders=Date",
                    headers=headers,
                    timeout=15,
                )
                if not m_resp.ok:
                    continue
                m_data = m_resp.json()
                hdrs = {h["name"].lower(): h["value"] for h in m_data.get("payload", {}).get("headers", [])}
                labels = m_data.get("labelIds", [])
                emails.append({
                    "id": m["id"],
                    "sender": hdrs.get("from", "Unknown"),
                    "subject": hdrs.get("subject", "(No Subject)"),
                    "snippet": m_data.get("snippet", ""),
                    "received_at": hdrs.get("date", ""),
                    "unread": "UNREAD" in labels,
                    "important": "IMPORTANT" in labels,
                })
    return jsonify({
        "emails": emails,
        "google_connected": bool(token_data),
        "gmail_error": gmail_error,
    })


@app.route("/api/emails/sync", methods=["POST"])
def api_sync_emails():
    token_data = session.get("google_token") or {}
    access_token = token_data.get("access_token")
    if not access_token:
        return jsonify({"error": "Google account not connected."}), 401
    headers = {"Authorization": f"Bearer {access_token}"}
    list_resp = http_requests.get(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages?maxResults=10",
        headers=headers,
        timeout=15,
    )
    if not list_resp.ok:
        return jsonify({"error": "Failed to fetch Gmail messages."}), list_resp.status_code
    msg_ids = [m["id"] for m in list_resp.json().get("messages", [])]
    synced = []
    for mid in msg_ids:
        m_resp = http_requests.get(
            f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{mid}?format=metadata&metadataHeaders=From&metadataHeaders=Subject&metadataHeaders=Date",
            headers=headers,
            timeout=15,
        )
        if not m_resp.ok:
            continue
        m_data = m_resp.json()
        hdrs = {h["name"].lower(): h["value"] for h in m_data.get("payload", {}).get("headers", [])}
        synced.append({
            "id": mid,
            "sender": hdrs.get("from", "Unknown"),
            "subject": hdrs.get("subject", "(No Subject)"),
            "snippet": m_data.get("snippet", ""),
            "received_at": hdrs.get("date", ""),
        })
    return jsonify({"emails": synced, "google_connected": True})


@app.route("/api/emails/summarize", methods=["POST"])
def api_summarize_email():
    if not chat:
        return jsonify({"error": "Gemini API is not configured."}), 400
    data = request.get_json(silent=True) or {}
    subject = data.get("subject", "(No Subject)")
    sender = data.get("sender", "Unknown")
    snippet = data.get("snippet", "")
    prompt = f"Summarize this email in 2-3 concise bullet points and list any deadline or follow-up action:\nFrom: {sender}\nSubject: {subject}\nSnippet: {snippet}"
    try:
        res = chat.send_message(prompt)
        return jsonify({"summary": res.text})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/chat", methods=["POST"])
@app.route("/api/assistant/chat", methods=["POST"])
def chat_message():
    data = request.get_json(silent=True) or {}
    user_message = data.get("message", "")

    if not isinstance(user_message, str) or not user_message.strip():
        return jsonify({"reply": "Please enter a message."}), 400

    if not chat:
        return jsonify({
            "reply": "Gemini API is not configured. Please check your GEMINI_API_KEY in .env."
        }), 503

    clean_msg = user_message.strip()
    add_chat_message(Config.DATABASE_PATH, "user", clean_msg)

    # Inject live SQLite tasks & events context so Gemini never asks for existing data
    pending_tasks = [t for t in get_all_tasks(Config.DATABASE_PATH) if t.get("status") != "completed"]
    upcoming_events = get_all_events(Config.DATABASE_PATH)[:10]
    today_str = datetime.now().strftime("%Y-%m-%d")

    context_lines = [
        f"[Context: Today is {today_str}.",
        f"Pending tasks ({len(pending_tasks)}): " + (
            "; ".join(
                f"#{t['id']} '{t['title']}' (priority={t['priority']}, status={t['status']}, deadline={t['deadline'] or 'none'})"
                for t in pending_tasks[:15]
            ) if pending_tasks else "None"
        ),
        f"Upcoming events ({len(upcoming_events)}): " + (
            "; ".join(
                f"'{e['title']}' on {e['event_date']} {e['start_time']}-{e['end_time']}"
                for e in upcoming_events
            ) if upcoming_events else "None"
        ) + "]",
        f"User message: {clean_msg}",
    ]
    prompt_with_context = "\n".join(context_lines)

    try:
        response = chat.send_message(prompt_with_context)
        raw_reply = response.text or ""

        # Extract and validate optional ```json_actions ... ``` block into proposed_actions
        created_actions = []
        match = re.search(r"```json_actions\s*(.*?)\s*```", raw_reply, re.DOTALL)
        if match:
            try:
                actions_list = json.loads(match.group(1))
                if isinstance(actions_list, list):
                    for item in actions_list:
                        if not isinstance(item, dict):
                            continue
                        atype = item.get("action_type")
                        summary = (item.get("summary") or "").strip()
                        payload = item.get("payload") or {}
                        if not atype or not summary or not isinstance(payload, dict):
                            continue
                        if atype == "create_event":
                            title = (payload.get("title") or "").strip()
                            ev_date = (payload.get("event_date") or "").strip()
                            s_time = (payload.get("start_time") or "").strip()
                            e_time = (payload.get("end_time") or "").strip()
                            if not title or title.lower() in {"high priority task", "task", "untitled"}:
                                continue
                            if not re.match(r"^\d{4}-\d{2}-\d{2}$", ev_date) or ev_date < today_str:
                                continue
                            if not re.match(r"^\d{2}:\d{2}$", s_time) or not re.match(r"^\d{2}:\d{2}$", e_time) or s_time >= e_time:
                                continue
                        act = create_proposed_action(
                            Config.DATABASE_PATH,
                            action_type=atype,
                            summary=summary,
                            payload=payload,
                        )
                        created_actions.append(act)
            except Exception:
                app.logger.warning("Failed to parse json_actions block from Gemini reply")
            raw_reply = re.sub(r"```json_actions\s*.*?\s*```", "", raw_reply, flags=re.DOTALL).strip()

        add_chat_message(Config.DATABASE_PATH, "assistant", raw_reply)
        return jsonify({"reply": raw_reply, "proposed_actions": created_actions})
    except Exception:
        app.logger.exception("Gemini API error")
        return jsonify({
            "reply": "AI is temporarily unavailable. Please try again later."
        }), 503


@app.route("/api/assistant/history", methods=["GET"])
def api_chat_history():
    return jsonify({
        "history": get_chat_history(Config.DATABASE_PATH),
        "can_restore": has_archived_chat_history(Config.DATABASE_PATH),
    })


@app.route("/api/assistant/history", methods=["DELETE"])
def api_clear_chat_history():
    clear_chat_history(Config.DATABASE_PATH)
    return jsonify({
        "cleared": True,
        "can_restore": has_archived_chat_history(Config.DATABASE_PATH),
    })


@app.route("/api/assistant/history/restore", methods=["POST"])
def api_restore_chat_history():
    history = restore_chat_history(Config.DATABASE_PATH)
    return jsonify({"history": history, "can_restore": False})


@app.route("/api/assistant/actions", methods=["GET"])
def api_get_actions():
    actions = get_proposed_actions(Config.DATABASE_PATH, status="pending")
    return jsonify({"actions": actions})


@app.route("/api/assistant/actions/<int:action_id>/<decision>", methods=["POST"])
def api_resolve_action(action_id: int, decision: str):
    if decision not in {"approve", "reject"}:
        return jsonify({"error": "Invalid decision."}), 400
    try:
        action = resolve_proposed_action(Config.DATABASE_PATH, action_id, decision)
        if not action:
            return jsonify({"error": "Action not found."}), 404
        return jsonify({"action": action})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/schedule/plan-day", methods=["POST"])
def api_plan_day():
    from datetime import timezone, timedelta
    now_ist = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    data = request.get_json(silent=True) or {}
    target_date = data.get("date") or now_ist.strftime("%Y-%m-%d")
    work_start = int(data.get("work_start_min", 9 * 60))
    work_end = int(data.get("work_end_min", 18 * 60))
    break_min = int(data.get("break_min", 15))

    def _to_min(hhmm: str) -> int:
        try:
            h, m = map(int, hhmm.split(":"))
            return h * 60 + m
        except Exception:
            return 0

    def _to_hhmm(m: int) -> str:
        return f"{m // 60:02d}:{m % 60:02d}"

    # Collect existing busy intervals
    busy = []
    for ev in get_all_events(Config.DATABASE_PATH):
        if ev.get("event_date") == target_date and not ev.get("all_day"):
            busy.append((_to_min(ev.get("start_time", "09:00")), _to_min(ev.get("end_time", "10:00"))))
    busy.sort()

    prio_rank = {"high": 0, "medium": 1, "low": 2}
    tasks = [t for t in get_all_tasks(Config.DATABASE_PATH) if t.get("status") != "completed"]
    tasks.sort(key=lambda t: (prio_rank.get(t.get("priority", "medium"), 1), t.get("deadline") or "9999-99-99"))

    proposed = []
    from datetime import timezone, timedelta
    now_ist = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    if target_date == now_ist.strftime("%Y-%m-%d"):
        now_min = now_ist.hour * 60 + now_ist.minute
        # Round up to next 15-minute boundary
        rounded_now = ((now_min + 14) // 15) * 15
        cursor = max(work_start, rounded_now)
    else:
        cursor = work_start
    for t in tasks[:6]:
        dur = 45 if t.get("priority") == "high" else 30
        while True:
            if cursor + dur > work_end:
                break
            conflict = next(((s, e) for s, e in busy if not (cursor + dur <= s or cursor >= e)), None)
            if conflict:
                cursor = max(cursor + 15, conflict[1] + break_min)
                continue
            proposed.append({
                "task_id": t["id"],
                "title": t["title"],
                "priority": t.get("priority", "medium"),
                "event_date": target_date,
                "start_time": _to_hhmm(cursor),
                "end_time": _to_hhmm(cursor + dur),
                "duration_min": dur,
            })
            busy.append((cursor, cursor + dur))
            busy.sort()
            cursor += dur + break_min
            break

    return jsonify({"date": target_date, "schedule": proposed})


@app.route("/welcome")
def welcome():
    if session.get("user"):
        return redirect(url_for("home"))
    return render_template("welcome.html")


@app.route("/get-started")
def get_started():
    if session.get("user"):
        return redirect(url_for("home"))
    return render_template("get_started.html")


@app.route("/guest")
def guest_login():
    session["user"] = {"id": 0, "name": "Guest User", "email": "guest@daypilot.local", "is_guest": True}
    return redirect(url_for("home"))


@app.route("/auth/microsoft")
def auth_microsoft():
    if not os.environ.get("MICROSOFT_CLIENT_ID"):
        return "Microsoft OAuth requires MICROSOFT_CLIENT_ID and MICROSOFT_CLIENT_SECRET in .env.", 400
    return redirect(url_for("login"))


@app.route("/auth/apple")
def auth_apple():
    if not os.environ.get("APPLE_CLIENT_ID"):
        return "Apple Sign In requires APPLE_CLIENT_ID and APPLE_TEAM_ID in .env.", 400
    return redirect(url_for("login"))


@app.before_request
def require_login_for_workspace():
    protected = {"home", "tasks", "calendar", "emails", "assistant", "settings"}
    if request.endpoint in protected and not session.get("user"):
        return redirect(url_for("welcome"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        otp_input = request.form.get("otp", "").strip()
        pending = session.get("pending_otp") or {}
        if not otp_input or otp_input != pending.get("otp") or email != pending.get("email") or time.time() > pending.get("expires_at", 0):
            return render_template("register.html", error="Invalid or expired email OTP."), 400
        user = get_user_by_email(Config.DATABASE_PATH, email)
        if not user or not check_password_hash(user["password_hash"], password):
            return render_template("login.html", error="Invalid email or password."), 401
        session.pop("google_token", None)
        session["user"] = {"id": user["id"], "name": user["name"], "email": user["email"]}
        return redirect(url_for("home"))
    return render_template("login.html")


@app.route("/api/auth/send-otp", methods=["POST"])
def api_send_otp():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    if not email or "@" not in email:
        return jsonify({"error": "Enter a valid email address."}), 400
    otp = str(secrets.randbelow(9000) + 1000)
    session["pending_otp"] = {"email": email, "otp": otp, "expires_at": time.time() + 300}
    html_body = f"""<div style="font-family:Inter,Arial,sans-serif;max-width:460px;margin:20px auto;padding:24px;border-radius:14px;border:1px solid #e2e8f0;background:#ffffff;color:#0f172a;">
                    <div style="font-weight:700;font-size:16px;color:#7c3aed;margin-bottom:12px;">✦ DayPilot AI</div>
                    <p style="margin:0 0 16px;font-size:14px;color:#475569;">Use the verification code below to complete your sign-up:</p>
                    <div style="font-size:28px;font-weight:800;letter-spacing:8px;text-align:center;padding:14px;border-radius:10px;background:#f5f3ff;color:#6d28d9;margin-bottom:16px;">{otp}</div>
                    <p style="margin:0;font-size:12px;color:#64748b;">This code expires in 5 minutes. If you didn't request this, you can safely ignore this email.</p>
                </div>"""

    resend_key = os.environ.get("RESEND_API_KEY", "")
    if resend_key:
        try:
            r = http_requests.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
                json={
                    "from": os.environ.get("RESEND_FROM", "DayPilot AI <onboarding@resend.dev>"),
                    "to": [email],
                    "subject": "DayPilot AI — Email Verification OTP",
                    "html": html_body,
                },
                timeout=10,
            )
            if r.ok:
                return jsonify({"sent": True, "message": "OTP sent to your email."})
        except Exception:
            pass

    smtp_host = os.environ.get("SMTP_HOST", "")
    smtp_user = os.environ.get("SMTP_USER", "")
    smtp_pass = os.environ.get("SMTP_PASS", "")
    if smtp_host and smtp_user and smtp_pass:
        try:
            import smtplib
            from email.message import EmailMessage
            msg = EmailMessage()
            msg["Subject"] = "DayPilot AI — Email Verification OTP"
            msg["From"] = smtp_user
            msg["To"] = email
            msg.set_content(f"Your DayPilot AI verification code is: {otp} (valid for 5 minutes).")
            msg.add_alternative(
                f"""<div style="font-family:Inter,Arial,sans-serif;max-width:460px;margin:20px auto;padding:24px;border-radius:14px;border:1px solid #e2e8f0;background:#ffffff;color:#0f172a;">
                    <div style="font-weight:700;font-size:16px;color:#7c3aed;margin-bottom:12px;">✦ DayPilot AI</div>
                    <p style="margin:0 0 16px;font-size:14px;color:#475569;">Use the verification code below to complete your sign-up:</p>
                    <div style="font-size:28px;font-weight:800;letter-spacing:8px;text-align:center;padding:14px;border-radius:10px;background:#f5f3ff;color:#6d28d9;margin-bottom:16px;">{otp}</div>
                    <p style="margin:0;font-size:12px;color:#64748b;">This code expires in 5 minutes. If you didn't request this, you can safely ignore this email.</p>
                </div>""",
                subtype="html",
            )
            with smtplib.SMTP_SSL(smtp_host, int(os.environ.get("SMTP_PORT", 465)), timeout=8) as s:
                s.login(smtp_user, smtp_pass)
                s.send_message(msg)
            return jsonify({"sent": True, "message": "OTP sent to your email."})
        except Exception:
            pass
    return jsonify({"sent": True, "dev_otp": otp, "message": f"SMTP blocked/unavailable — use OTP: {otp}"})


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        otp_input = request.form.get("otp", "").strip()
        pending = session.get("pending_otp") or {}
        if not otp_input or otp_input != pending.get("otp") or email != pending.get("email") or time.time() > pending.get("expires_at", 0):
            return render_template("register.html", error="Invalid or expired email OTP."), 400
        if len(password) < 6:
            return render_template("register.html", error="Password must be at least 6 characters."), 400
        try:
            user = create_user(Config.DATABASE_PATH, name, email, generate_password_hash(password))
            for title, prio in [
                ("Connect your Google Calendar & Gmail", "high"),
                ("Add your top priority task for today", "medium"),
                ("Try asking DayPilot AI to plan your day", "low"),
            ]:
                create_task(Config.DATABASE_PATH, title=title, priority=prio, user_id=user["id"])
            session.pop("google_token", None)
            session["user"] = {"id": user["id"], "name": user["name"], "email": user["email"]}
            return redirect(url_for("home"))
        except ValueError as exc:
            return render_template("register.html", error=str(exc)), 400
    return render_template("register.html")


@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Settings API
# ---------------------------------------------------------------------------

@app.route("/api/settings/profile", methods=["POST"])
def api_settings_profile():
    user_session = session.get("user")
    if not user_session:
        return jsonify({"error": "Please sign in to update your profile."}), 401
    data = request.get_json(silent=True) or {}
    try:
        updated = update_user_profile(
            Config.DATABASE_PATH,
            user_session["id"],
            name=data.get("name", ""),
            email=data.get("email", ""),
            phone=data.get("phone", ""),
        )
        session["user"] = {"id": updated["id"], "name": updated["name"], "email": updated["email"]}
        return jsonify({"profile": updated, "message": "Profile updated successfully."})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/settings/password", methods=["POST"])
def api_settings_password():
    user_session = session.get("user")
    if not user_session:
        return jsonify({"error": "Please sign in to change your password."}), 401
    data = request.get_json(silent=True) or {}
    current_pw = data.get("current_password", "")
    new_pw = data.get("new_password", "")
    confirm_pw = data.get("confirm_password", "")

    if not current_pw or not new_pw or not confirm_pw:
        return jsonify({"error": "All password fields are required."}), 400
    if len(new_pw) < 6:
        return jsonify({"error": "New password must be at least 6 characters."}), 400
    if new_pw != confirm_pw:
        return jsonify({"error": "New password and confirmation do not match."}), 400

    user = get_user_by_email(Config.DATABASE_PATH, user_session["email"])
    if not user or not check_password_hash(user["password_hash"], current_pw):
        return jsonify({"error": "Current password is incorrect."}), 400

    update_user_password(Config.DATABASE_PATH, user_session["id"], generate_password_hash(new_pw))
    return jsonify({"message": "Password updated successfully."})


@app.route("/api/settings/preferences", methods=["POST"])
def api_settings_preferences():
    user_session = session.get("user")
    uid = user_session["id"] if user_session else 0
    data = request.get_json(silent=True) or {}

    updates = {}
    if "profile_visibility" in data and data["profile_visibility"] in {"private", "team", "public"}:
        updates["profile_visibility"] = data["profile_visibility"]
    if "theme" in data and data["theme"] in {"dark", "light", "system"}:
        updates["theme"] = data["theme"]
    if "language" in data and data["language"] in {"en", "hi", "es", "fr", "de"}:
        updates["language"] = data["language"]
    for bool_key in ("data_collection", "email_notifications", "task_reminders", "calendar_notifications", "security_alerts"):
        if bool_key in data:
            updates[bool_key] = 1 if data[bool_key] else 0

    prefs = update_user_settings(Config.DATABASE_PATH, uid, updates)
    return jsonify({"preferences": prefs, "message": "Settings saved."})


@app.route("/api/settings/2fa", methods=["POST"])
def api_settings_2fa():
    data = request.get_json(silent=True) or {}
    enabled = bool(data.get("enabled", True))
    path = os.path.join(os.path.dirname(Config.DATABASE_PATH), "2fa.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"enabled": enabled}, f)
    return jsonify({"enabled": enabled, "message": "Two-Factor Authentication enabled." if enabled else "Two-Factor Authentication disabled."})


@app.route("/api/settings/privacy/clear-chat", methods=["POST"])
def api_settings_clear_chat():
    clear_chat_history(Config.DATABASE_PATH)
    return jsonify({"message": "Chat history cleared."})


@app.route("/api/settings/privacy/export", methods=["GET"])
def api_settings_export():
    user_session = session.get("user")
    uid = user_session["id"] if user_session else 0
    export_payload = {
        "profile": get_user_by_id(Config.DATABASE_PATH, uid) if user_session else None,
        "preferences": get_user_settings(Config.DATABASE_PATH, uid),
        "tasks": get_all_tasks(Config.DATABASE_PATH),
        "events": get_all_events(Config.DATABASE_PATH),
        "chat_history": get_chat_history(Config.DATABASE_PATH, limit=500),
    }
    resp = jsonify(export_payload)
    resp.headers["Content-Disposition"] = "attachment; filename=daypilot-personal-data.json"
    return resp


@app.route("/api/settings/privacy/delete-account", methods=["POST"])
def api_settings_delete_account():
    user_session = session.get("user")
    if not user_session:
        return jsonify({"error": "No signed-in account to delete."}), 401
    data = request.get_json(silent=True) or {}
    if data.get("confirmation") != "DELETE":
        return jsonify({"error": "Type DELETE to confirm account deletion."}), 400
    delete_user_account(Config.DATABASE_PATH, user_session["id"])
    session.pop("user", None)
    session.pop("google_token", None)
    return jsonify({"deleted": True, "redirect": url_for("login")})


# ---------------------------------------------------------------------------
# Google OAuth 2.0 Scaffold
# ---------------------------------------------------------------------------

@app.route("/auth/google")
def auth_google():
    if not Config.GOOGLE_CLIENT_ID or not Config.GOOGLE_CLIENT_SECRET:
        return jsonify({
            "error": "Google OAuth is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env."
        }), 400

    params = urlencode({
        "client_id": Config.GOOGLE_CLIENT_ID,
        "redirect_uri": Config.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile https://www.googleapis.com/auth/calendar.readonly https://www.googleapis.com/auth/gmail.readonly",
        "access_type": "offline",
        "prompt": "consent",
    })
    return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")


@app.route("/auth/google/callback")
def auth_google_callback():
    code = request.args.get("code")
    if not code:
        return redirect(url_for("settings"))
    resp = http_requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": Config.GOOGLE_CLIENT_ID,
            "client_secret": Config.GOOGLE_CLIENT_SECRET,
            "redirect_uri": Config.GOOGLE_REDIRECT_URI,
            "grant_type": "authorization_code",
        },
        timeout=15,
    )
    if resp.ok:
        token_data = resp.json()
        token_data["connected"] = True
        _save_google_token(token_data)
    else:
        print("Google token exchange failed:", resp.status_code, resp.text)
        session["google_token"] = {"code": code, "connected": True, "error": resp.text}
    return redirect(url_for("settings"))


@app.route("/auth/google/disconnect", methods=["POST"])
def auth_google_disconnect():
    session.pop("google_token", None)
    return jsonify({"disconnected": True})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
