"""
SQLite database helper for DayPilot AI.

Provides a clean, beginner-friendly connection helper, initializes the
local database tables, and implements CRUD helpers for locally stored tasks.
"""

from datetime import datetime
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

VALID_STATUSES = {"todo", "in_progress", "completed"}
VALID_PRIORITIES = {"high", "medium", "low"}
VALID_ACTION_TYPES = {"create_task", "update_task", "complete_task", "delete_task", "create_event"}


def get_db_connection(database_path: str) -> sqlite3.Connection:
    """Open a connection to the SQLite database with row access by column name."""
    conn = sqlite3.connect(database_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(database_path: str) -> None:
    """Create the instance directory and initialize empty starter tables if needed."""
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
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS proposed_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action_type TEXT NOT NULL,
                summary TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                event_date TEXT NOT NULL,
                start_time TEXT DEFAULT '',
                end_time TEXT DEFAULT '',
                category TEXT DEFAULT 'general',
                description TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS emails (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender TEXT NOT NULL,
                subject TEXT NOT NULL,
                snippet TEXT DEFAULT '',
                received_at TEXT DEFAULT '',
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                phone TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        # Safe migration for existing users table
        cols = [r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
        if "phone" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN phone TEXT DEFAULT ''")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER PRIMARY KEY,
                profile_visibility TEXT NOT NULL DEFAULT 'private',
                data_collection INTEGER NOT NULL DEFAULT 1,
                theme TEXT NOT NULL DEFAULT 'dark',
                language TEXT NOT NULL DEFAULT 'en',
                email_notifications INTEGER NOT NULL DEFAULT 1,
                task_reminders INTEGER NOT NULL DEFAULT 1,
                calendar_notifications INTEGER NOT NULL DEFAULT 1,
                security_alerts INTEGER NOT NULL DEFAULT 1,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def _row_to_dict(row: sqlite3.Row) -> dict:
    """Convert a SQLite row object into a JSON-serializable dictionary."""
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"] or "",
        "status": row["status"],
        "priority": row["priority"],
        "deadline": row["deadline"] or "",
        "created_at": row["created_at"],
    }


def _ensure_user_id_column(conn: sqlite3.Connection, table: str) -> None:
    cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if "user_id" not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN user_id INTEGER NOT NULL DEFAULT 0")
        conn.commit()


def get_all_tasks(database_path: str, priority: Optional[str] = None, user_id: int = 0) -> list[dict]:
    """Return locally stored tasks for the given user ordered by deadline and newest first."""
    conn = get_db_connection(database_path)
    try:
        _ensure_user_id_column(conn, "tasks")
        if priority and priority in VALID_PRIORITIES:
            rows = conn.execute(
                """
                SELECT id, title, description, status, priority, deadline, created_at
                FROM tasks
                WHERE user_id = ? AND priority = ?
                ORDER BY CASE WHEN deadline = '' THEN 1 ELSE 0 END, deadline ASC, id DESC
                """,
                (user_id, priority),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, title, description, status, priority, deadline, created_at
                FROM tasks
                WHERE user_id = ?
                ORDER BY CASE WHEN deadline = '' THEN 1 ELSE 0 END, deadline ASC, id DESC
                """,
                (user_id,),
            ).fetchall()
        return [_row_to_dict(row) for row in rows]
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

        return {
            "todo": counts["todo"],
            "in_progress": counts["in_progress"],
            "completed": counts["completed"],
            "pending": pending,
            "total": total,
            "completion_rate": completion_rate,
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
    user_id: int = 0,
) -> dict:
    """Insert a new task into SQLite and return the created record."""
    clean_status = status if status in VALID_STATUSES else "todo"
    clean_priority = priority if priority in VALID_PRIORITIES else "medium"

    conn = get_db_connection(database_path)
    try:
        _ensure_user_id_column(conn, "tasks")
        cursor = conn.execute(
            """
            INSERT INTO tasks (title, description, status, priority, deadline, user_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (title.strip(), description.strip(), clean_status, clean_priority, deadline.strip(), user_id),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, title, description, status, priority, deadline, created_at FROM tasks WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def update_task(database_path: str, task_id: int, updates: dict) -> Optional[dict]:
    """Update an existing task in SQLite and return the updated record, or None if missing."""
    conn = get_db_connection(database_path)
    try:
        existing = conn.execute(
            "SELECT id, title, description, status, priority, deadline, created_at FROM tasks WHERE id = ?",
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

        conn.execute(
            """
            UPDATE tasks
            SET title = ?, description = ?, status = ?, priority = ?, deadline = ?
            WHERE id = ?
            """,
            (title, description, status, priority, deadline, task_id),
        )
        conn.commit()

        row = conn.execute(
            "SELECT id, title, description, status, priority, deadline, created_at FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
        return _row_to_dict(row)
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


def _action_row_to_dict(row: sqlite3.Row) -> dict:
    """Convert a proposed_actions SQLite row into a dictionary."""
    try:
        payload = json.loads(row["payload_json"])
    except (ValueError, TypeError):
        payload = {}
    return {
        "id": row["id"],
        "action_type": row["action_type"],
        "summary": row["summary"],
        "payload": payload,
        "status": row["status"],
        "created_at": row["created_at"],
    }


def get_proposed_actions(database_path: str, status: Optional[str] = "pending") -> list[dict]:
    """Return proposed actions stored in SQLite, optionally filtered by status."""
    conn = get_db_connection(database_path)
    try:
        if status:
            rows = conn.execute(
                """
                SELECT id, action_type, summary, payload_json, status, created_at
                FROM proposed_actions
                WHERE status = ?
                ORDER BY id DESC
                """,
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, action_type, summary, payload_json, status, created_at
                FROM proposed_actions
                ORDER BY id DESC
                """
            ).fetchall()
        return [_action_row_to_dict(row) for row in rows]
    finally:
        conn.close()


def create_proposed_action(
    database_path: str,
    action_type: str,
    summary: str,
    payload: dict,
) -> dict:
    """Save a pending AI proposed action in SQLite."""
    clean_type = action_type if action_type in VALID_ACTION_TYPES else "create_task"
    conn = get_db_connection(database_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO proposed_actions (action_type, summary, payload_json, status)
            VALUES (?, ?, ?, 'pending')
            """,
            (clean_type, summary.strip(), json.dumps(payload)),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, action_type, summary, payload_json, status, created_at FROM proposed_actions WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        return _action_row_to_dict(row)
    finally:
        conn.close()


def resolve_proposed_action(database_path: str, action_id: int, decision: str) -> Optional[dict]:
    """
    Approve or reject a pending proposed action.
    If approved, applies the corresponding change to the local SQLite tasks table.
    """
    conn = get_db_connection(database_path)
    try:
        row = conn.execute(
            "SELECT id, action_type, summary, payload_json, status, created_at FROM proposed_actions WHERE id = ?",
            (action_id,),
        ).fetchone()
        if row is None:
            return None

        action = _action_row_to_dict(row)
        if action["status"] != "pending":
            return {"action": action, "task": None, "already_resolved": True}

        if decision == "reject":
            conn.execute(
                "UPDATE proposed_actions SET status = 'rejected' WHERE id = ?",
                (action_id,),
            )
            conn.commit()
            updated_row = conn.execute(
                "SELECT id, action_type, summary, payload_json, status, created_at FROM proposed_actions WHERE id = ?",
                (action_id,),
            ).fetchone()
            return {"action": _action_row_to_dict(updated_row), "task": None}

        # Execute approved action on local tasks
        payload = action["payload"]
        action_type = action["action_type"]
        affected_task = None

        if action_type == "create_task":
            title = str(payload.get("title") or "").strip()
            if not title:
                return {"error": "Proposed task has an empty title."}
            affected_task = create_task(
                database_path,
                title=title,
                description=str(payload.get("description") or ""),
                status=str(payload.get("status") or "todo").lower(),
                priority=str(payload.get("priority") or "medium").lower(),
                deadline=str(payload.get("deadline") or ""),
            )
        elif action_type in {"update_task", "complete_task"}:
            task_id = payload.get("task_id")
            if not isinstance(task_id, int):
                return {"error": "Proposed action is missing a valid task_id."}
            updates = dict(payload)
            if action_type == "complete_task":
                updates["status"] = "completed"
            affected_task = update_task(database_path, task_id, updates)
            if affected_task is None:
                return {"error": "Target task no longer exists."}
        elif action_type == "delete_task":
            task_id = payload.get("task_id")
            if not isinstance(task_id, int) or not delete_task(database_path, task_id):
                return {"error": "Target task no longer exists."}
        elif action_type == "create_event":
            create_event(
                database_path,
                title=payload.get("title", row["summary"]),
                event_date=payload.get("event_date", datetime.now().strftime("%Y-%m-%d")),
                start_time=payload.get("start_time", ""),
                end_time=payload.get("end_time", ""),
                category=payload.get("category", "focus"),
                description=payload.get("description", ""),
            )

        conn.execute(
            "UPDATE proposed_actions SET status = 'approved' WHERE id = ?",
            (action_id,),
        )
        conn.commit()
        updated_row = conn.execute(
            "SELECT id, action_type, summary, payload_json, status, created_at FROM proposed_actions WHERE id = ?",
            (action_id,),
        ).fetchone()
        return {"action": _action_row_to_dict(updated_row), "task": affected_task}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Calendar Events CRUD
# ---------------------------------------------------------------------------

def get_all_events(database_path: str, user_id: int = 0) -> list[dict]:
    """Return locally stored calendar events for the given user ordered by date and start time."""
    conn = get_db_connection(database_path)
    try:
        _ensure_user_id_column(conn, "events")
        rows = conn.execute(
            """
            SELECT id, title, event_date, start_time, end_time, category, description, created_at
            FROM events
            WHERE user_id = ?
            ORDER BY event_date ASC, start_time ASC, id DESC
            """,
            (user_id,),
        ).fetchall()
        return [
            {
                "id": r["id"],
                "title": r["title"],
                "event_date": r["event_date"],
                "start_time": r["start_time"] or "",
                "end_time": r["end_time"] or "",
                "category": r["category"] or "general",
                "description": r["description"] or "",
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    finally:
        conn.close()


def create_event(
    database_path: str,
    title: str,
    event_date: str,
    start_time: str = "",
    end_time: str = "",
    category: str = "general",
    description: str = "",
) -> dict:
    """Insert a new calendar event and return the created record."""
    clean_title = (title or "").strip()
    if not clean_title:
        raise ValueError("Event title is required.")
    clean_date = (event_date or "").strip()
    if not clean_date:
        raise ValueError("Event date is required.")

    conn = get_db_connection(database_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO events (title, event_date, start_time, end_time, category, description)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (clean_title, clean_date, start_time.strip(), end_time.strip(), category.strip() or "general", description.strip()),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, title, event_date, start_time, end_time, category, description, created_at FROM events WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


def delete_event(database_path: str, event_id: int) -> bool:
    """Delete a calendar event by ID."""
    conn = get_db_connection(database_path)
    try:
        cursor = conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Chat History CRUD
# ---------------------------------------------------------------------------

def _ensure_chat_archive_column(conn: sqlite3.Connection) -> None:
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(chat_messages)").fetchall()}
    if "is_archived" not in cols:
        conn.execute("ALTER TABLE chat_messages ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0")
        conn.commit()


def get_chat_history(database_path: str, limit: int = 50) -> list[dict]:
    """Return recent active chat messages ordered oldest-first."""
    conn = get_db_connection(database_path)
    try:
        _ensure_chat_archive_column(conn)
        rows = conn.execute(
            """
            SELECT id, role, content, created_at
            FROM chat_messages
            WHERE is_archived = 0
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]
    finally:
        conn.close()


def add_chat_message(database_path: str, role: str, content: str) -> dict:
    """Persist a chat message ('user' or 'assistant')."""
    conn = get_db_connection(database_path)
    try:
        _ensure_chat_archive_column(conn)
        cursor = conn.execute(
            "INSERT INTO chat_messages (role, content, is_archived) VALUES (?, ?, 0)",
            (role, content),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, role, content, created_at FROM chat_messages WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


def clear_chat_history(database_path: str) -> None:
    """Archive current active chat messages so they can be restored once."""
    conn = get_db_connection(database_path)
    try:
        _ensure_chat_archive_column(conn)
        conn.execute("DELETE FROM chat_messages WHERE is_archived = 1")
        conn.execute("UPDATE chat_messages SET is_archived = 1 WHERE is_archived = 0")
        conn.commit()
    finally:
        conn.close()


def has_archived_chat_history(database_path: str) -> bool:
    """Return True if there are archived chat messages available to restore."""
    conn = get_db_connection(database_path)
    try:
        _ensure_chat_archive_column(conn)
        row = conn.execute(
            "SELECT 1 FROM chat_messages WHERE is_archived = 1 LIMIT 1"
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def restore_chat_history(database_path: str) -> list[dict]:
    """Restore archived chat messages back to active history."""
    conn = get_db_connection(database_path)
    try:
        _ensure_chat_archive_column(conn)
        conn.execute("UPDATE chat_messages SET is_archived = 0 WHERE is_archived = 1")
        conn.commit()
    finally:
        conn.close()
    return get_chat_history(database_path)


# ---------------------------------------------------------------------------
# Emails CRUD
# ---------------------------------------------------------------------------

def get_all_emails(database_path: str) -> list[dict]:
    """Return all locally cached emails."""
    conn = get_db_connection(database_path)
    try:
        rows = conn.execute(
            "SELECT id, sender, subject, snippet, received_at, is_read, created_at FROM emails ORDER BY id DESC"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Users & Authentication CRUD
# ---------------------------------------------------------------------------

def create_user(database_path: str, name: str, email: str, password_hash: str) -> dict:
    """Create a new user account."""
    clean_name = (name or "").strip()
    clean_email = (email or "").strip().lower()
    if not clean_name:
        raise ValueError("Name is required.")
    if not clean_email or "@" not in clean_email:
        raise ValueError("A valid email is required.")

    conn = get_db_connection(database_path)
    try:
        cursor = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (clean_name, clean_email, password_hash),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        return dict(row)
    except sqlite3.IntegrityError:
        raise ValueError("An account with this email already exists.")
    finally:
        conn.close()


def get_user_by_email(database_path: str, email: str) -> Optional[dict]:
    """Fetch a user record by email."""
    clean_email = (email or "").strip().lower()
    conn = get_db_connection(database_path)
    try:
        row = conn.execute(
            "SELECT id, name, email, password_hash, created_at FROM users WHERE email = ?",
            (clean_email,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_user_by_id(database_path: str, user_id: int) -> Optional[dict]:
    """Fetch a user record by ID (without password_hash)."""
    conn = get_db_connection(database_path)
    try:
        row = conn.execute(
            "SELECT id, name, email, phone, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def update_user_profile(database_path: str, user_id: int, name: str, email: str, phone: str = "") -> dict:
    """Update user's name, email, and phone."""
    clean_name = (name or "").strip()
    clean_email = (email or "").strip().lower()
    clean_phone = (phone or "").strip()
    if not clean_name:
        raise ValueError("Full name is required.")
    if not clean_email or "@" not in clean_email:
        raise ValueError("A valid email address is required.")

    conn = get_db_connection(database_path)
    try:
        conn.execute(
            "UPDATE users SET name = ?, email = ?, phone = ? WHERE id = ?",
            (clean_name, clean_email, clean_phone, user_id),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, name, email, phone, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if not row:
            raise ValueError("User not found.")
        return dict(row)
    except sqlite3.IntegrityError:
        raise ValueError("That email address is already in use.")
    finally:
        conn.close()


def update_user_password(database_path: str, user_id: int, new_password_hash: str) -> None:
    """Update a user's password hash."""
    conn = get_db_connection(database_path)
    try:
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (new_password_hash, user_id),
        )
        conn.commit()
    finally:
        conn.close()


def get_user_settings(database_path: str, user_id: int) -> dict:
    """Return user settings, creating defaults if not present."""
    conn = get_db_connection(database_path)
    try:
        row = conn.execute(
            "SELECT * FROM user_settings WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if not row:
            conn.execute("INSERT INTO user_settings (user_id) VALUES (?)", (user_id,))
            conn.commit()
            row = conn.execute(
                "SELECT * FROM user_settings WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        return dict(row)
    finally:
        conn.close()


def update_user_settings(database_path: str, user_id: int, updates: dict) -> dict:
    """Update allowed user_settings fields."""
    allowed = {
        "profile_visibility",
        "data_collection",
        "theme",
        "language",
        "email_notifications",
        "task_reminders",
        "calendar_notifications",
        "security_alerts",
    }
    get_user_settings(database_path, user_id)
    fields = []
    values = []
    for k, v in updates.items():
        if k in allowed:
            fields.append(f"{k} = ?")
            values.append(v)
    if not fields:
        return get_user_settings(database_path, user_id)

    values.append(user_id)
    conn = get_db_connection(database_path)
    try:
        conn.execute(
            f"UPDATE user_settings SET {', '.join(fields)}, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?",
            values,
        )
        conn.commit()
        return get_user_settings(database_path, user_id)
    finally:
        conn.close()


def delete_user_account(database_path: str, user_id: int) -> None:
    """Delete a user account and its settings."""
    conn = get_db_connection(database_path)
    try:
        conn.execute("DELETE FROM user_settings WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
    finally:
        conn.close()
