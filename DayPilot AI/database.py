"""
SQLite database helper for DayPilot AI.

Manages local persistence for tasks, calendar events, AI assistant messages,
proposed actions, Google OAuth tokens, synced email cache, and app settings.
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

VALID_STATUSES = {"todo", "in_progress", "completed"}
VALID_PRIORITIES = {"high", "medium", "low"}
VALID_ACTION_STATUSES = {"pending", "approved", "rejected", "executed", "failed"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_db_connection(database_path: str) -> sqlite3.Connection:
    """Open a connection to the SQLite database with row access by column name."""
    conn = sqlite3.connect(database_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    """Safely add a column to an existing table if it does not already exist."""
    existing = {
        row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
    }
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db(database_path: str) -> None:
    """Create the instance directory and initialize/migrate the SQLite schema."""
    db_file = Path(database_path)
    db_file.parent.mkdir(parents=True, exist_ok=True)

    conn = get_db_connection(database_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'todo',
                priority TEXT NOT NULL DEFAULT 'medium',
                deadline TEXT DEFAULT '',
                position INTEGER DEFAULT 0,
                source TEXT DEFAULT 'local',
                completed_at TEXT DEFAULT '',
                updated_at TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        _ensure_column(conn, "tasks", "position", "INTEGER DEFAULT 0")
        _ensure_column(conn, "tasks", "source", "TEXT DEFAULT 'local'")
        _ensure_column(conn, "tasks", "completed_at", "TEXT DEFAULT ''")
        _ensure_column(conn, "tasks", "updated_at", "TEXT DEFAULT ''")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS calendar_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                external_id TEXT DEFAULT '',
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                event_date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                location TEXT DEFAULT '',
                attendees_json TEXT DEFAULT '[]',
                color TEXT DEFAULT 'blue',
                source TEXT NOT NULL DEFAULT 'local',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS assistant_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                provider TEXT DEFAULT '',
                model TEXT DEFAULT '',
                meta_json TEXT DEFAULT '{}',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS proposed_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id INTEGER,
                action_type TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT DEFAULT '',
                payload_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'pending',
                result_text TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                resolved_at TEXT DEFAULT '',
                FOREIGN KEY (message_id) REFERENCES assistant_messages(id) ON DELETE CASCADE
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS oauth_tokens (
                provider TEXT PRIMARY KEY,
                access_token TEXT DEFAULT '',
                refresh_token TEXT DEFAULT '',
                expires_at INTEGER DEFAULT 0,
                scope TEXT DEFAULT '',
                account_email TEXT DEFAULT '',
                account_name TEXT DEFAULT '',
                account_picture TEXT DEFAULT '',
                updated_at TEXT DEFAULT ''
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT DEFAULT '',
                is_secret INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT DEFAULT ''
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS emails_cache (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                gmail_id TEXT UNIQUE NOT NULL,
                thread_id TEXT DEFAULT '',
                sender TEXT DEFAULT '',
                subject TEXT DEFAULT '',
                snippet TEXT DEFAULT '',
                body_preview TEXT DEFAULT '',
                received_at TEXT DEFAULT '',
                is_unread INTEGER NOT NULL DEFAULT 0,
                is_important INTEGER NOT NULL DEFAULT 0,
                ai_summary TEXT DEFAULT '',
                detected_deadline TEXT DEFAULT '',
                fetched_at TEXT DEFAULT ''
            )
            """
        )

        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Tasks CRUD
# ---------------------------------------------------------------------------

def _task_row_to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"] or "",
        "status": row["status"],
        "priority": row["priority"],
        "deadline": row["deadline"] or "",
        "position": row["position"] if "position" in row.keys() else 0,
        "source": (row["source"] if "source" in row.keys() else "local") or "local",
        "completed_at": (row["completed_at"] if "completed_at" in row.keys() else "") or "",
        "updated_at": (row["updated_at"] if "updated_at" in row.keys() else "") or "",
        "created_at": row["created_at"],
    }


def get_all_tasks(database_path: str, priority: Optional[str] = None) -> list[dict]:
    """Return all locally stored tasks ordered by stage position, deadline, and newest first."""
    conn = get_db_connection(database_path)
    try:
        if priority and priority in VALID_PRIORITIES:
            rows = conn.execute(
                """
                SELECT id, title, description, status, priority, deadline, position, source, completed_at, updated_at, created_at
                FROM tasks
                WHERE priority = ?
                ORDER BY position ASC, CASE WHEN deadline = '' THEN 1 ELSE 0 END, deadline ASC, id DESC
                """,
                (priority,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, title, description, status, priority, deadline, position, source, completed_at, updated_at, created_at
                FROM tasks
                ORDER BY position ASC, CASE WHEN deadline = '' THEN 1 ELSE 0 END, deadline ASC, id DESC
                """
            ).fetchall()
        return [_task_row_to_dict(row) for row in rows]
    finally:
        conn.close()


def get_task_stats(database_path: str) -> dict:
    """Return task counts and completion percentage for the dashboard overview."""
    conn = get_db_connection(database_path)
    try:
        rows = conn.execute(
            "SELECT status, COUNT(*) AS count FROM tasks GROUP BY status"
        ).fetchall()
        counts = {"todo": 0, "in_progress": 0, "completed": 0}
        for row in rows:
            if row["status"] in counts:
                counts[row["status"]] = row["count"]

        pending = counts["todo"] + counts["in_progress"]
        total = pending + counts["completed"]
        completion_rate = round((counts["completed"] / total) * 100) if total > 0 else 0

        high_pending = conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE status != 'completed' AND priority = 'high'"
        ).fetchone()[0]

        today_str = datetime.now().strftime("%Y-%m-%d")
        overdue_count = conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE status != 'completed' AND deadline != '' AND deadline < ?",
            (today_str,),
        ).fetchone()[0]

        return {
            "todo": counts["todo"],
            "in_progress": counts["in_progress"],
            "completed": counts["completed"],
            "pending": pending,
            "total": total,
            "completion_rate": completion_rate,
            "high_priority_pending": high_pending,
            "overdue": overdue_count,
        }
    finally:
        conn.close()


def create_task(
    database_path: str,
    title: str,
    description: str = "",
    status: str = "todo",
    priority: str = "medium",
    deadline: str = "",
    source: str = "local",
) -> dict:
    """Insert a new task into SQLite and return the created record."""
    clean_status = status if status in VALID_STATUSES else "todo"
    clean_priority = priority if priority in VALID_PRIORITIES else "medium"
    now = _utc_now()
    completed_at = now if clean_status == "completed" else ""

    conn = get_db_connection(database_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO tasks (title, description, status, priority, deadline, source, completed_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                title.strip(),
                description.strip(),
                clean_status,
                clean_priority,
                deadline.strip(),
                source.strip() or "local",
                completed_at,
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            """
            SELECT id, title, description, status, priority, deadline, position, source, completed_at, updated_at, created_at
            FROM tasks WHERE id = ?
            """,
            (cursor.lastrowid,),
        ).fetchone()
        return _task_row_to_dict(row)
    finally:
        conn.close()


def update_task(database_path: str, task_id: int, updates: dict) -> Optional[dict]:
    """Update an existing task in SQLite and return the updated record, or None if missing."""
    conn = get_db_connection(database_path)
    try:
        existing = conn.execute(
            """
            SELECT id, title, description, status, priority, deadline, position, source, completed_at, updated_at, created_at
            FROM tasks WHERE id = ?
            """,
            (task_id,),
        ).fetchone()
        if existing is None:
            return None

        raw_title = updates.get("title")
        title = str(raw_title).strip() if raw_title is not None else existing["title"]
        if not title:
            title = existing["title"]

        description = (
            str(updates["description"] or "").strip()
            if "description" in updates
            else (existing["description"] or "")
        )
        status = updates.get("status", existing["status"])
        if status not in VALID_STATUSES:
            status = existing["status"]

        priority = updates.get("priority", existing["priority"])
        if priority not in VALID_PRIORITIES:
            priority = existing["priority"]

        deadline = (
            str(updates["deadline"] or "").strip()
            if "deadline" in updates
            else (existing["deadline"] or "")
        )

        position = (
            int(updates["position"])
            if "position" in updates and updates["position"] is not None
            else (existing["position"] or 0)
        )

        now = _utc_now()
        if status == "completed" and existing["status"] != "completed":
            completed_at = now
        elif status != "completed":
            completed_at = ""
        else:
            completed_at = existing["completed_at"] or ""

        conn.execute(
            """
            UPDATE tasks
            SET title = ?, description = ?, status = ?, priority = ?, deadline = ?, position = ?, completed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (title, description, status, priority, deadline, position, completed_at, now, task_id),
        )
        conn.commit()

        row = conn.execute(
            """
            SELECT id, title, description, status, priority, deadline, position, source, completed_at, updated_at, created_at
            FROM tasks WHERE id = ?
            """,
            (task_id,),
        ).fetchone()
        return _task_row_to_dict(row)
    finally:
        conn.close()


def delete_task(database_path: str, task_id: int) -> bool:
    """Delete a task by ID. Returns True if a row was removed."""
    conn = get_db_connection(database_path)
    try:
        cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def clear_completed_tasks(database_path: str) -> int:
    """Delete all completed tasks and return count removed."""
    conn = get_db_connection(database_path)
    try:
        cursor = conn.execute("DELETE FROM tasks WHERE status = 'completed'")
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Calendar Events CRUD (Local + Synced Google Cache)
# ---------------------------------------------------------------------------

def _event_row_to_dict(row: sqlite3.Row) -> dict:
    try:
        attendees = json.loads(row["attendees_json"] or "[]")
    except (ValueError, TypeError):
        attendees = []
    return {
        "id": row["id"],
        "external_id": row["external_id"] or "",
        "title": row["title"],
        "description": row["description"] or "",
        "date": row["event_date"],
        "start_time": row["start_time"],
        "end_time": row["end_time"],
        "location": row["location"] or "",
        "attendees": attendees if isinstance(attendees, list) else [],
        "color": row["color"] or "blue",
        "source": row["source"] or "local",
        "created_at": row["created_at"],
    }


def get_calendar_events(
    database_path: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> list[dict]:
    """Fetch local and synced calendar events, optionally bounded by YYYY-MM-DD dates."""
    conn = get_db_connection(database_path)
    try:
        query = "SELECT * FROM calendar_events WHERE 1=1"
        params: list[Any] = []
        if start_date:
            query += " AND event_date >= ?"
            params.append(start_date)
        if end_date:
            query += " AND event_date <= ?"
            params.append(end_date)
        query += " ORDER BY event_date ASC, start_time ASC, id ASC"
        rows = conn.execute(query, params).fetchall()
        return [_event_row_to_dict(r) for r in rows]
    finally:
        conn.close()


def create_calendar_event(
    database_path: str,
    title: str,
    event_date: str,
    start_time: str,
    end_time: str,
    description: str = "",
    location: str = "",
    attendees: Optional[list] = None,
    color: str = "blue",
    source: str = "local",
    external_id: str = "",
) -> dict:
    """Create a calendar event in SQLite."""
    conn = get_db_connection(database_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO calendar_events
                (external_id, title, description, event_date, start_time, end_time, location, attendees_json, color, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                external_id.strip(),
                title.strip(),
                description.strip(),
                event_date.strip(),
                start_time.strip(),
                end_time.strip(),
                location.strip(),
                json.dumps(attendees or []),
                color.strip() or "blue",
                source.strip() or "local",
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM calendar_events WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return _event_row_to_dict(row)
    finally:
        conn.close()


def update_calendar_event(database_path: str, event_id: int, updates: dict) -> Optional[dict]:
    """Update a calendar event in SQLite."""
    conn = get_db_connection(database_path)
    try:
        existing = conn.execute(
            "SELECT * FROM calendar_events WHERE id = ?", (event_id,)
        ).fetchone()
        if existing is None:
            return None

        title = str(updates.get("title", existing["title"])).strip() or existing["title"]
        description = str(updates.get("description", existing["description"] or "")).strip()
        event_date = str(updates.get("date", existing["event_date"])).strip() or existing["event_date"]
        start_time = str(updates.get("start_time", existing["start_time"])).strip() or existing["start_time"]
        end_time = str(updates.get("end_time", existing["end_time"])).strip() or existing["end_time"]
        location = str(updates.get("location", existing["location"] or "")).strip()
        color = str(updates.get("color", existing["color"] or "blue")).strip()

        conn.execute(
            """
            UPDATE calendar_events
            SET title = ?, description = ?, event_date = ?, start_time = ?, end_time = ?, location = ?, color = ?
            WHERE id = ?
            """,
            (title, description, event_date, start_time, end_time, location, color, event_id),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM calendar_events WHERE id = ?", (event_id,)
        ).fetchone()
        return _event_row_to_dict(row)
    finally:
        conn.close()


def delete_calendar_event(database_path: str, event_id: int) -> Optional[dict]:
    """Delete a calendar event and return the removed record (useful for Google sync deletion)."""
    conn = get_db_connection(database_path)
    try:
        existing = conn.execute(
            "SELECT * FROM calendar_events WHERE id = ?", (event_id,)
        ).fetchone()
        if existing is None:
            return None
        record = _event_row_to_dict(existing)
        conn.execute("DELETE FROM calendar_events WHERE id = ?", (event_id,))
        conn.commit()
        return record
    finally:
        conn.close()


def replace_google_calendar_events(database_path: str, events: list[dict]) -> int:
    """Replace cached Google Calendar events with freshly fetched events."""
    conn = get_db_connection(database_path)
    try:
        conn.execute("DELETE FROM calendar_events WHERE source = 'google'")
        for ev in events:
            conn.execute(
                """
                INSERT INTO calendar_events
                    (external_id, title, description, event_date, start_time, end_time, location, attendees_json, color, source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'google')
                """,
                (
                    ev.get("external_id", ""),
                    ev.get("title", "Untitled Event"),
                    ev.get("description", ""),
                    ev.get("date", ""),
                    ev.get("start_time", "09:00"),
                    ev.get("end_time", "10:00"),
                    ev.get("location", ""),
                    json.dumps(ev.get("attendees", [])),
                    ev.get("color", "indigo"),
                ),
            )
        conn.commit()
        return len(events)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Assistant Messages & Proposed Actions
# ---------------------------------------------------------------------------

def get_assistant_history(database_path: str, limit: int = 60) -> dict:
    """Return persisted chat messages and proposed actions."""
    conn = get_db_connection(database_path)
    try:
        msg_rows = conn.execute(
            """
            SELECT id, role, content, provider, model, meta_json, created_at
            FROM assistant_messages
            ORDER BY id ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        action_rows = conn.execute(
            """
            SELECT id, message_id, action_type, title, summary, payload_json, status, result_text, created_at, resolved_at
            FROM proposed_actions
            ORDER BY id DESC
            LIMIT 50
            """
        ).fetchall()

        messages = []
        for r in msg_rows:
            try:
                meta = json.loads(r["meta_json"] or "{}")
            except (ValueError, TypeError):
                meta = {}
            messages.append(
                {
                    "id": r["id"],
                    "role": r["role"],
                    "content": r["content"],
                    "provider": r["provider"] or "",
                    "model": r["model"] or "",
                    "meta": meta,
                    "created_at": r["created_at"],
                }
            )

        actions = []
        for a in action_rows:
            try:
                payload = json.loads(a["payload_json"] or "{}")
            except (ValueError, TypeError):
                payload = {}
            actions.append(
                {
                    "id": a["id"],
                    "message_id": a["message_id"],
                    "action_type": a["action_type"],
                    "title": a["title"],
                    "summary": a["summary"] or "",
                    "payload": payload,
                    "status": a["status"],
                    "result_text": a["result_text"] or "",
                    "created_at": a["created_at"],
                    "resolved_at": a["resolved_at"] or "",
                }
            )

        return {"messages": messages, "actions": actions}
    finally:
        conn.close()


def add_assistant_message(
    database_path: str,
    role: str,
    content: str,
    provider: str = "",
    model: str = "",
    meta: Optional[dict] = None,
) -> dict:
    """Persist a user or assistant message."""
    conn = get_db_connection(database_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO assistant_messages (role, content, provider, model, meta_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (role, content, provider, model, json.dumps(meta or {})),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM assistant_messages WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return {
            "id": row["id"],
            "role": row["role"],
            "content": row["content"],
            "provider": row["provider"] or "",
            "model": row["model"] or "",
            "meta": meta or {},
            "created_at": row["created_at"],
        }
    finally:
        conn.close()


def add_proposed_action(
    database_path: str,
    message_id: Optional[int],
    action_type: str,
    title: str,
    summary: str,
    payload: dict,
) -> dict:
    """Persist a proposed AI action awaiting user approval."""
    conn = get_db_connection(database_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO proposed_actions (message_id, action_type, title, summary, payload_json, status)
            VALUES (?, ?, ?, ?, ?, 'pending')
            """,
            (message_id, action_type, title.strip(), summary.strip(), json.dumps(payload)),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM proposed_actions WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return {
            "id": row["id"],
            "message_id": row["message_id"],
            "action_type": row["action_type"],
            "title": row["title"],
            "summary": row["summary"] or "",
            "payload": payload,
            "status": row["status"],
            "result_text": "",
            "created_at": row["created_at"],
            "resolved_at": "",
        }
    finally:
        conn.close()


def get_proposed_action(database_path: str, action_id: int) -> Optional[dict]:
    """Fetch a single proposed action by ID."""
    conn = get_db_connection(database_path)
    try:
        row = conn.execute(
            "SELECT * FROM proposed_actions WHERE id = ?", (action_id,)
        ).fetchone()
        if not row:
            return None
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (ValueError, TypeError):
            payload = {}
        return {
            "id": row["id"],
            "message_id": row["message_id"],
            "action_type": row["action_type"],
            "title": row["title"],
            "summary": row["summary"] or "",
            "payload": payload,
            "status": row["status"],
            "result_text": row["result_text"] or "",
            "created_at": row["created_at"],
            "resolved_at": row["resolved_at"] or "",
        }
    finally:
        conn.close()


def resolve_proposed_action(
    database_path: str, action_id: int, status: str, result_text: str = ""
) -> Optional[dict]:
    """Update proposed action status and execution result."""
    clean_status = status if status in VALID_ACTION_STATUSES else "pending"
    now = _utc_now()
    conn = get_db_connection(database_path)
    try:
        conn.execute(
            """
            UPDATE proposed_actions
            SET status = ?, result_text = ?, resolved_at = ?
            WHERE id = ?
            """,
            (clean_status, result_text, now, action_id),
        )
        conn.commit()
    finally:
        conn.close()
    return get_proposed_action(database_path, action_id)


def clear_assistant_history(database_path: str) -> None:
    """Clear conversation history and pending proposals."""
    conn = get_db_connection(database_path)
    try:
        conn.execute("DELETE FROM proposed_actions")
        conn.execute("DELETE FROM assistant_messages")
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# OAuth Tokens & Server-Side Settings
# ---------------------------------------------------------------------------

def save_oauth_token(
    database_path: str,
    provider: str,
    access_token: str,
    refresh_token: str = "",
    expires_at: int = 0,
    scope: str = "",
    account_email: str = "",
    account_name: str = "",
    account_picture: str = "",
) -> None:
    """Store or update OAuth tokens safely on the server."""
    conn = get_db_connection(database_path)
    try:
        existing = conn.execute(
            "SELECT refresh_token FROM oauth_tokens WHERE provider = ?", (provider,)
        ).fetchone()
        effective_refresh = refresh_token or (existing["refresh_token"] if existing else "")
        conn.execute(
            """
            INSERT INTO oauth_tokens
                (provider, access_token, refresh_token, expires_at, scope, account_email, account_name, account_picture, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(provider) DO UPDATE SET
                access_token = excluded.access_token,
                refresh_token = excluded.refresh_token,
                expires_at = excluded.expires_at,
                scope = excluded.scope,
                account_email = excluded.account_email,
                account_name = excluded.account_name,
                account_picture = excluded.account_picture,
                updated_at = excluded.updated_at
            """,
            (
                provider,
                access_token,
                effective_refresh,
                int(expires_at),
                scope,
                account_email,
                account_name,
                account_picture,
                _utc_now(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def get_oauth_token(database_path: str, provider: str) -> Optional[dict]:
    """Fetch OAuth token row for internal server use only (never serialize tokens to client)."""
    conn = get_db_connection(database_path)
    try:
        row = conn.execute(
            "SELECT * FROM oauth_tokens WHERE provider = ?", (provider,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def delete_oauth_token(database_path: str, provider: str) -> None:
    """Remove OAuth token and optionally cached Google/Gmail items."""
    conn = get_db_connection(database_path)
    try:
        conn.execute("DELETE FROM oauth_tokens WHERE provider = ?", (provider,))
        if provider == "google":
            conn.execute("DELETE FROM calendar_events WHERE source = 'google'")
            conn.execute("DELETE FROM emails_cache")
        conn.commit()
    finally:
        conn.close()


def set_setting(database_path: str, key: str, value: str, is_secret: bool = False) -> None:
    """Store a server-side app setting or secret."""
    conn = get_db_connection(database_path)
    try:
        conn.execute(
            """
            INSERT INTO app_settings (key, value, is_secret, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                is_secret = excluded.is_secret,
                updated_at = excluded.updated_at
            """,
            (key, value, 1 if is_secret else 0, _utc_now()),
        )
        conn.commit()
    finally:
        conn.close()


def get_setting(database_path: str, key: str, default: str = "") -> str:
    """Retrieve a server-side setting value."""
    conn = get_db_connection(database_path)
    try:
        row = conn.execute(
            "SELECT value FROM app_settings WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row and row["value"] is not None else default
    finally:
        conn.close()


def get_public_preferences(database_path: str) -> dict:
    """Return non-secret user preferences safe to expose to the UI."""
    defaults = {
        "llm_provider": "auto",
        "openai_model": "gpt-4o-mini",
        "gemini_model": "gemini-2.5-flash",
        "ollama_model": "llama3.2",
        "ollama_url": "http://127.0.0.1:11434",
        "workday_start": "09:00",
        "workday_end": "18:00",
        "reduced_motion": "false",
    }
    conn = get_db_connection(database_path)
    try:
        rows = conn.execute(
            "SELECT key, value FROM app_settings WHERE is_secret = 0"
        ).fetchall()
        for r in rows:
            if r["key"] in defaults and r["value"] != "":
                defaults[r["key"]] = r["value"]
        return defaults
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Emails Cache
# ---------------------------------------------------------------------------

def replace_emails_cache(database_path: str, emails: list[dict]) -> int:
    """Replace cached Gmail messages with newly synced messages."""
    now = _utc_now()
    conn = get_db_connection(database_path)
    try:
        conn.execute("DELETE FROM emails_cache")
        for em in emails:
            conn.execute(
                """
                INSERT INTO emails_cache
                    (gmail_id, thread_id, sender, subject, snippet, body_preview, received_at, is_unread, is_important, ai_summary, detected_deadline, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    em.get("gmail_id", ""),
                    em.get("thread_id", ""),
                    em.get("sender", ""),
                    em.get("subject", "(No Subject)"),
                    em.get("snippet", ""),
                    em.get("body_preview", ""),
                    em.get("received_at", ""),
                    1 if em.get("is_unread") else 0,
                    1 if em.get("is_important") else 0,
                    em.get("ai_summary", ""),
                    em.get("detected_deadline", ""),
                    now,
                ),
            )
        conn.commit()
        return len(emails)
    finally:
        conn.close()


def get_cached_emails(database_path: str) -> list[dict]:
    """Return cached emails ordered by importance and fetch order."""
    conn = get_db_connection(database_path)
    try:
        rows = conn.execute(
            """
            SELECT id, gmail_id, thread_id, sender, subject, snippet, body_preview, received_at,
                   is_unread, is_important, ai_summary, detected_deadline, fetched_at
            FROM emails_cache
            ORDER BY is_important DESC, is_unread DESC, id ASC
            """
        ).fetchall()
        return [
            {
                "id": r["id"],
                "gmail_id": r["gmail_id"],
                "thread_id": r["thread_id"],
                "sender": r["sender"],
                "subject": r["subject"],
                "snippet": r["snippet"],
                "body_preview": r["body_preview"],
                "received_at": r["received_at"],
                "is_unread": bool(r["is_unread"]),
                "is_important": bool(r["is_important"]),
                "ai_summary": r["ai_summary"] or "",
                "detected_deadline": r["detected_deadline"] or "",
                "fetched_at": r["fetched_at"] or "",
            }
            for r in rows
        ]
    finally:
        conn.close()


def update_email_ai_metadata(
    database_path: str, gmail_id: str, ai_summary: str, detected_deadline: str = ""
) -> None:
    """Attach AI-generated summary and deadline extraction to a cached email."""
    conn = get_db_connection(database_path)
    try:
        conn.execute(
            """
            UPDATE emails_cache
            SET ai_summary = ?, detected_deadline = ?
            WHERE gmail_id = ?
            """,
            (ai_summary.strip(), detected_deadline.strip(), gmail_id),
        )
        conn.commit()
    finally:
        conn.close()
