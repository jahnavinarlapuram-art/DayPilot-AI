"""
DayPilot AI - Main Flask Application

Production-ready personal AI assistant backend integrating:
- Local SQLite tasks, calendar events, assistant history, and action approvals
- Multi-provider LLM assistant (OpenAI, Gemini, Ollama) with server-side keys
- Google OAuth 2.0 for Google Calendar & Gmail sync + confirmed email sending
"""

from __future__ import annotations

import secrets
from datetime import datetime
from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from config import Config
from database import (
    VALID_PRIORITIES,
    VALID_STATUSES,
    add_assistant_message,
    add_proposed_action,
    clear_assistant_history,
    clear_completed_tasks,
    create_calendar_event,
    create_task,
    delete_calendar_event,
    delete_oauth_token,
    delete_task,
    get_all_tasks,
    get_assistant_history,
    get_cached_emails,
    get_calendar_events,
    get_proposed_action,
    get_public_preferences,
    get_task_stats,
    init_db,
    resolve_proposed_action,
    set_setting,
    update_calendar_event,
    update_email_ai_metadata,
    update_task,
)
from services.google_service import (
    build_google_auth_url,
    create_google_calendar_event,
    delete_google_calendar_event,
    exchange_code_for_tokens,
    send_gmail_message,
    sync_gmail_messages,
    sync_google_calendar,
)
from services.llm_service import (
    analyze_emails_with_llm,
    compute_free_slots,
    probe_ollama,
    resolve_active_provider,
    run_assistant_turn,
    test_llm_connection,
)


def create_app() -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__)
    app.config.from_object(Config)

    db_path = app.config["DATABASE_PATH"]
    init_db(db_path)

    @app.context_processor
    def inject_global_context():
        integrations = Config.integration_status()
        prefs = get_public_preferences(db_path)
        connected_count = sum(
            1
            for k in ("llm", "google_calendar", "gmail")
            if integrations[k]["connected"]
        )
        return {
            "app_name": app.config["APP_NAME"],
            "integrations": integrations,
            "connected_integrations_count": connected_count,
            "user_prefs": prefs,
        }

    # --------------------------------------------------
    # Page Routes
    # --------------------------------------------------

    @app.route("/")
    def dashboard():
        stats = get_task_stats(db_path)
        today_str = datetime.now().strftime("%Y-%m-%d")
        today_events = get_calendar_events(db_path, start_date=today_str, end_date=today_str)
        all_tasks = get_all_tasks(db_path)
        active_tasks = [t for t in all_tasks if t["status"] != "completed"][:6]
        emails_list = get_cached_emails(db_path)[:5]
        prefs = get_public_preferences(db_path)
        free_slots = compute_free_slots(
            today_events,
            today_str,
            prefs["workday_start"],
            prefs["workday_end"],
        )
        return render_template(
            "dashboard.html",
            active_page="dashboard",
            task_stats=stats,
            today_events=today_events,
            active_tasks=active_tasks,
            important_emails=emails_list,
            free_slots=free_slots,
            today_str=today_str,
        )

    @app.route("/assistant")
    def assistant():
        suggested_prompts = [
            "Organize my day based on my schedule and tasks",
            "Find free time today for focused deep work",
            "Prioritize my pending tasks by urgency",
            "Summarize my important emails and extract deadlines",
        ]
        creds = Config.get_runtime_credentials()
        provider, model = resolve_active_provider(creds)
        return render_template(
            "assistant.html",
            active_page="assistant",
            suggested_prompts=suggested_prompts,
            llm_live=bool(provider),
            llm_provider=provider or "",
            llm_model=model or "",
        )

    @app.route("/calendar")
    def calendar():
        prefs = get_public_preferences(db_path)
        return render_template(
            "calendar.html",
            active_page="calendar",
            workday_start=prefs["workday_start"],
            workday_end=prefs["workday_end"],
        )

    @app.route("/tasks")
    def tasks():
        return render_template("tasks.html", active_page="tasks")

    @app.route("/emails")
    def emails():
        return render_template("emails.html", active_page="emails")

    @app.route("/settings")
    def settings():
        creds = Config.get_runtime_credentials()
        ollama_probe = probe_ollama(creds["ollama_url"])
        oauth_banner = session.pop("oauth_notice", None)
        return render_template(
            "settings.html",
            active_page="settings",
            ollama_probe=ollama_probe,
            oauth_notice=oauth_banner,
            google_redirect_uri=creds["google_redirect_uri"],
            has_openai_key=bool(creds["openai_api_key"]),
            has_gemini_key=bool(creds["gemini_api_key"]),
            has_google_client=bool(creds["google_client_id"] and creds["google_client_secret"]),
        )

    # --------------------------------------------------
    # Tasks API
    # --------------------------------------------------

    @app.route("/api/tasks", methods=["GET"])
    def api_list_tasks():
        priority = request.args.get("priority", "").strip().lower() or None
        tasks_list = get_all_tasks(db_path, priority=priority)
        stats = get_task_stats(db_path)
        return jsonify({"tasks": tasks_list, "stats": stats})

    @app.route("/api/tasks", methods=["POST"])
    def api_create_task():
        payload = request.get_json(silent=True) or {}
        title = str(payload.get("title") or "").strip()
        if not title:
            return jsonify({"error": "Task title is required."}), 400

        description = str(payload.get("description") or "")
        status = str(payload.get("status") or "todo").strip().lower()
        priority = str(payload.get("priority") or "medium").strip().lower()
        deadline = str(payload.get("deadline") or "").strip()
        source = str(payload.get("source") or "local").strip().lower()

        if status not in VALID_STATUSES:
            return jsonify({"error": "Invalid task status."}), 400
        if priority not in VALID_PRIORITIES:
            return jsonify({"error": "Invalid task priority."}), 400

        task = create_task(
            db_path,
            title=title,
            description=description,
            status=status,
            priority=priority,
            deadline=deadline,
            source=source,
        )
        stats = get_task_stats(db_path)
        return jsonify({"task": task, "stats": stats}), 201

    @app.route("/api/tasks/<int:task_id>", methods=["PUT", "PATCH"])
    def api_update_task(task_id: int):
        payload = request.get_json(silent=True) or {}

        if "title" in payload and not str(payload["title"]).strip():
            return jsonify({"error": "Task title cannot be empty."}), 400
        if "status" in payload and payload["status"] not in VALID_STATUSES:
            return jsonify({"error": "Invalid task status."}), 400
        if "priority" in payload and payload["priority"] not in VALID_PRIORITIES:
            return jsonify({"error": "Invalid task priority."}), 400

        updated = update_task(db_path, task_id, payload)
        if updated is None:
            return jsonify({"error": "Task not found."}), 404

        stats = get_task_stats(db_path)
        return jsonify({"task": updated, "stats": stats})

    @app.route("/api/tasks/<int:task_id>", methods=["DELETE"])
    def api_delete_task(task_id: int):
        deleted = delete_task(db_path, task_id)
        if not deleted:
            return jsonify({"error": "Task not found."}), 404
        stats = get_task_stats(db_path)
        return jsonify({"deleted": True, "stats": stats})

    @app.route("/api/tasks/clear-completed", methods=["POST"])
    def api_clear_completed():
        removed = clear_completed_tasks(db_path)
        stats = get_task_stats(db_path)
        return jsonify({"removed": removed, "stats": stats})

    # --------------------------------------------------
    # Calendar API
    # --------------------------------------------------

    @app.route("/api/calendar/events", methods=["GET"])
    def api_list_events():
        start_date = request.args.get("start") or None
        end_date = request.args.get("end") or None
        events = get_calendar_events(db_path, start_date=start_date, end_date=end_date)
        return jsonify({"events": events, "integrations": Config.integration_status()})

    @app.route("/api/calendar/events", methods=["POST"])
    def api_create_event():
        payload = request.get_json(silent=True) or {}
        title = str(payload.get("title") or "").strip()
        event_date = str(payload.get("date") or "").strip()
        start_time = str(payload.get("start_time") or "").strip()
        end_time = str(payload.get("end_time") or "").strip()

        if not title or not event_date or not start_time or not end_time:
            return jsonify({"error": "Title, date, start time, and end time are required."}), 400
        if end_time <= start_time:
            return jsonify({"error": "End time must be after start time."}), 400

        description = str(payload.get("description") or "").strip()
        location = str(payload.get("location") or "").strip()
        color = str(payload.get("color") or "blue").strip()
        sync_google = bool(payload.get("sync_to_google"))

        external_id = ""
        source = "local"
        integrations = Config.integration_status()
        if sync_google and integrations["google_calendar"]["connected"]:
            try:
                created_remote = create_google_calendar_event(
                    db_path,
                    Config.get_runtime_credentials(),
                    {
                        "title": title,
                        "date": event_date,
                        "start_time": start_time,
                        "end_time": end_time,
                        "description": description,
                        "location": location,
                    },
                )
                external_id = created_remote.get("id", "")
                source = "google"
                color = "indigo"
            except Exception as exc:
                return jsonify({"error": f"Google Calendar sync failed: {exc}"}), 502

        event = create_calendar_event(
            db_path,
            title=title,
            event_date=event_date,
            start_time=start_time,
            end_time=end_time,
            description=description,
            location=location,
            color=color,
            source=source,
            external_id=external_id,
        )
        return jsonify({"event": event}), 201

    @app.route("/api/calendar/events/<int:event_id>", methods=["PATCH", "PUT"])
    def api_update_event(event_id: int):
        payload = request.get_json(silent=True) or {}
        if "start_time" in payload and "end_time" in payload:
            if payload["end_time"] <= payload["start_time"]:
                return jsonify({"error": "End time must be after start time."}), 400
        updated = update_calendar_event(db_path, event_id, payload)
        if updated is None:
            return jsonify({"error": "Event not found."}), 404
        return jsonify({"event": updated})

    @app.route("/api/calendar/events/<int:event_id>", methods=["DELETE"])
    def api_delete_event(event_id: int):
        removed = delete_calendar_event(db_path, event_id)
        if removed is None:
            return jsonify({"error": "Event not found."}), 404
        if removed.get("source") == "google" and removed.get("external_id"):
            try:
                delete_google_calendar_event(
                    db_path, Config.get_runtime_credentials(), removed["external_id"]
                )
            except Exception:
                pass
        return jsonify({"deleted": True})

    @app.route("/api/calendar/free-slots", methods=["GET"])
    def api_free_slots():
        target_date = request.args.get("date") or datetime.now().strftime("%Y-%m-%d")
        min_minutes = int(request.args.get("min_minutes", 30))
        prefs = get_public_preferences(db_path)
        events = get_calendar_events(db_path, start_date=target_date, end_date=target_date)
        slots = compute_free_slots(
            events,
            target_date,
            prefs["workday_start"],
            prefs["workday_end"],
            min_minutes=min_minutes,
        )
        return jsonify({"date": target_date, "free_slots": slots})

    @app.route("/api/calendar/sync", methods=["POST"])
    def api_sync_calendar():
        integrations = Config.integration_status()
        if not integrations["google_calendar"]["connected"]:
            return jsonify({"error": "Google Calendar is not connected."}), 400
        try:
            synced = sync_google_calendar(db_path, Config.get_runtime_credentials())
            return jsonify({"synced_count": len(synced), "events": get_calendar_events(db_path)})
        except Exception as exc:
            return jsonify({"error": str(exc)}), 502

    # --------------------------------------------------
    # AI Assistant API
    # --------------------------------------------------

    @app.route("/api/assistant/history", methods=["GET"])
    def api_assistant_history():
        history = get_assistant_history(db_path)
        creds = Config.get_runtime_credentials()
        provider, model = resolve_active_provider(creds)
        return jsonify(
            {
                **history,
                "llm_live": bool(provider),
                "provider": provider or "",
                "model": model or "",
            }
        )

    @app.route("/api/assistant/history", methods=["DELETE"])
    def api_assistant_clear():
        clear_assistant_history(db_path)
        return jsonify({"cleared": True})

    @app.route("/api/assistant/chat", methods=["POST"])
    def api_assistant_chat():
        payload = request.get_json(silent=True) or {}
        message = str(payload.get("message") or "").strip()
        if not message:
            return jsonify({"error": "Message cannot be empty."}), 400

        include_tasks = payload.get("include_tasks", True)
        include_calendar = payload.get("include_calendar", True)
        include_emails = payload.get("include_emails", True)

        prior = get_assistant_history(db_path)["messages"]
        user_msg = add_assistant_message(db_path, "user", message)

        prefs = get_public_preferences(db_path)
        context = {
            "tasks": get_all_tasks(db_path) if include_tasks else [],
            "events": get_calendar_events(db_path) if include_calendar else [],
            "emails": get_cached_emails(db_path) if include_emails else [],
            "workday_start": prefs["workday_start"],
            "workday_end": prefs["workday_end"],
        }

        try:
            result = run_assistant_turn(
                message, prior, context, Config.get_runtime_credentials()
            )
        except Exception as exc:
            err_msg = f"Assistant request failed: {exc}"
            ai_msg = add_assistant_message(
                db_path, "assistant", err_msg, meta={"error": True}
            )
            return jsonify({"user_message": user_msg, "assistant_message": ai_msg, "actions": [], "error": err_msg}), 502

        if not result.get("connected"):
            notice = result.get("error", "No AI model connected.")
            ai_msg = add_assistant_message(
                db_path,
                "assistant",
                notice,
                meta={"disconnected": True},
            )
            return jsonify(
                {
                    "connected": False,
                    "user_message": user_msg,
                    "assistant_message": ai_msg,
                    "actions": [],
                }
            )

        ai_msg = add_assistant_message(
            db_path,
            "assistant",
            result["reply"],
            provider=result.get("provider", ""),
            model=result.get("model", ""),
        )

        created_actions = []
        for act in result.get("proposed_actions", []):
            created_actions.append(
                add_proposed_action(
                    db_path,
                    message_id=ai_msg["id"],
                    action_type=act["action_type"],
                    title=act["title"],
                    summary=act["summary"],
                    payload=act["payload"],
                )
            )

        return jsonify(
            {
                "connected": True,
                "user_message": user_msg,
                "assistant_message": ai_msg,
                "actions": created_actions,
            }
        )

    @app.route("/api/assistant/actions/<int:action_id>/approve", methods=["POST"])
    def api_approve_action(action_id: int):
        action = get_proposed_action(db_path, action_id)
        if not action:
            return jsonify({"error": "Proposed action not found."}), 404
        if action["status"] != "pending":
            return jsonify({"error": "Action has already been resolved."}), 400

        req_body = request.get_json(silent=True) or {}
        payload = action["payload"] or {}
        atype = action["action_type"]

        try:
            if atype == "create_task":
                task = create_task(
                    db_path,
                    title=str(payload.get("title") or action["title"]),
                    description=str(payload.get("description") or ""),
                    status=str(payload.get("status") or "todo"),
                    priority=str(payload.get("priority") or "medium"),
                    deadline=str(payload.get("deadline") or ""),
                    source="assistant",
                )
                updated = resolve_proposed_action(
                    db_path, action_id, "executed", f"Created task #{task['id']}: {task['title']}"
                )
                return jsonify({"action": updated, "created_task": task})

            if atype == "update_task":
                task_id = int(payload.get("task_id", 0))
                res = update_task(db_path, task_id, payload)
                if not res:
                    updated = resolve_proposed_action(
                        db_path, action_id, "failed", f"Task #{task_id} no longer exists."
                    )
                    return jsonify({"error": "Target task not found.", "action": updated}), 404
                updated = resolve_proposed_action(
                    db_path, action_id, "executed", f"Updated task #{task_id} ({res['status']})."
                )
                return jsonify({"action": updated, "updated_task": res})

            if atype == "create_event":
                today_str = datetime.now().strftime("%Y-%m-%d")
                ev_date = str(payload.get("date") or today_str)
                start_t = str(payload.get("start_time") or "09:00")
                end_t = str(payload.get("end_time") or "10:00")
                title = str(payload.get("title") or action["title"])
                desc = str(payload.get("description") or "")
                loc = str(payload.get("location") or "")

                integrations = Config.integration_status()
                source = "local"
                external_id = ""
                color = "blue"
                if integrations["google_calendar"]["connected"]:
                    remote = create_google_calendar_event(
                        db_path,
                        Config.get_runtime_credentials(),
                        {
                            "title": title,
                            "date": ev_date,
                            "start_time": start_t,
                            "end_time": end_t,
                            "description": desc,
                            "location": loc,
                        },
                    )
                    external_id = remote.get("id", "")
                    source = "google"
                    color = "indigo"

                ev = create_calendar_event(
                    db_path,
                    title=title,
                    event_date=ev_date,
                    start_time=start_t,
                    end_time=end_t,
                    description=desc,
                    location=loc,
                    color=color,
                    source=source,
                    external_id=external_id,
                )
                def _fmt_12h(hhmm: str) -> str:
                    try:
                        return datetime.strptime(hhmm.strip(), "%H:%M").strftime("%I:%M %p").lstrip("0")
                    except ValueError:
                        return hhmm

                updated = resolve_proposed_action(
                    db_path,
                    action_id,
                    "executed",
                    f"Scheduled '{ev['title']}' on {ev['date']} ({_fmt_12h(ev['start_time'])}–{_fmt_12h(ev['end_time'])} IST).",
                )
                return jsonify({"action": updated, "created_event": ev})

            if atype == "draft_email":
                if not req_body.get("confirmed"):
                    return jsonify(
                        {
                            "error": "Sending an email requires explicit user confirmation.",
                            "requires_confirmation": True,
                        }
                    ), 400
                integrations = Config.integration_status()
                if not integrations["gmail"]["connected"]:
                    return jsonify({"error": "Gmail is not connected. Connect Google in Settings first."}), 400
                to_addr = str(req_body.get("to") or payload.get("to") or "").strip()
                subject = str(req_body.get("subject") or payload.get("subject") or "").strip()
                body_text = str(req_body.get("body") or payload.get("body") or "").strip()
                if not to_addr or not subject:
                    return jsonify({"error": "Recipient and subject are required to send email."}), 400
                send_gmail_message(
                    db_path, Config.get_runtime_credentials(), to_addr, subject, body_text
                )
                updated = resolve_proposed_action(
                    db_path, action_id, "executed", f"Sent email to {to_addr}."
                )
                return jsonify({"action": updated})

            return jsonify({"error": f"Unsupported action type: {atype}"}), 400
        except Exception as exc:
            updated = resolve_proposed_action(db_path, action_id, "failed", str(exc))
            return jsonify({"error": str(exc), "action": updated}), 500

    @app.route("/api/assistant/actions/<int:action_id>/reject", methods=["POST"])
    def api_reject_action(action_id: int):
        action = get_proposed_action(db_path, action_id)
        if not action:
            return jsonify({"error": "Proposed action not found."}), 404
        updated = resolve_proposed_action(db_path, action_id, "rejected", "Dismissed by user.")
        return jsonify({"action": updated})

    # --------------------------------------------------
    # Emails API
    # --------------------------------------------------

    @app.route("/api/emails", methods=["GET"])
    def api_list_emails():
        return jsonify(
            {
                "emails": get_cached_emails(db_path),
                "integrations": Config.integration_status(),
            }
        )

    @app.route("/api/emails/sync", methods=["POST"])
    def api_sync_emails():
        integrations = Config.integration_status()
        if not integrations["gmail"]["connected"]:
            return jsonify({"error": "Gmail is not connected."}), 400
        try:
            synced = sync_gmail_messages(db_path, Config.get_runtime_credentials())
            return jsonify({"synced_count": len(synced), "emails": get_cached_emails(db_path)})
        except Exception as exc:
            return jsonify({"error": str(exc)}), 502

    @app.route("/api/emails/analyze", methods=["POST"])
    def api_analyze_emails():
        emails_list = get_cached_emails(db_path)
        if not emails_list:
            return jsonify({"error": "No emails synced to analyze yet."}), 400
        try:
            result = analyze_emails_with_llm(emails_list, Config.get_runtime_credentials())
            if not result.get("connected"):
                return jsonify({"error": result.get("error", "AI model not connected.")}), 400

            for s in result.get("summaries", []):
                gid = s.get("gmail_id")
                if gid:
                    update_email_ai_metadata(
                        db_path,
                        gid,
                        s.get("ai_summary", ""),
                        s.get("detected_deadline", ""),
                    )

            proposed_actions = []
            for t in result.get("proposed_tasks", [])[:5]:
                if t.get("title"):
                    proposed_actions.append(
                        add_proposed_action(
                            db_path,
                            message_id=None,
                            action_type="create_task",
                            title=t["title"],
                            summary=t.get("description") or "Extracted from inbox email",
                            payload={
                                "title": t["title"],
                                "description": t.get("description", ""),
                                "priority": t.get("priority", "medium"),
                                "deadline": t.get("deadline", ""),
                                "status": "todo",
                            },
                        )
                    )

            return jsonify(
                {
                    "emails": get_cached_emails(db_path),
                    "proposed_tasks_count": len(proposed_actions),
                    "proposed_actions": proposed_actions,
                }
            )
        except Exception as exc:
            return jsonify({"error": str(exc)}), 502

    @app.route("/api/emails/send", methods=["POST"])
    def api_send_email():
        payload = request.get_json(silent=True) or {}
        if not payload.get("confirmed"):
            return jsonify({"error": "Explicit user confirmation is required to send emails."}), 400
        integrations = Config.integration_status()
        if not integrations["gmail"]["connected"]:
            return jsonify({"error": "Gmail is not connected."}), 400

        to_addr = str(payload.get("to") or "").strip()
        subject = str(payload.get("subject") or "").strip()
        body_text = str(payload.get("body") or "").strip()
        if not to_addr or not subject or not body_text:
            return jsonify({"error": "Recipient, subject, and message body are required."}), 400

        try:
            sent = send_gmail_message(
                db_path, Config.get_runtime_credentials(), to_addr, subject, body_text
            )
            return jsonify({"sent": True, "id": sent.get("id", "")})
        except Exception as exc:
            return jsonify({"error": str(exc)}), 502

    # --------------------------------------------------
    # Google OAuth 2.0 Routes
    # --------------------------------------------------

    @app.route("/auth/google/start")
    def auth_google_start():
        creds = Config.get_runtime_credentials()
        if not (creds["google_client_id"] and creds["google_client_secret"]):
            session["oauth_notice"] = {
                "type": "error",
                "message": "Configure Google Client ID and Client Secret in Settings or .env before connecting.",
            }
            return redirect(url_for("settings"))

        state = secrets.token_urlsafe(24)
        session["google_oauth_state"] = state
        return redirect(build_google_auth_url(creds, state))

    @app.route("/auth/google/callback")
    def auth_google_callback():
        err = request.args.get("error")
        if err:
            session["oauth_notice"] = {"type": "error", "message": f"Google sign-in cancelled: {err}"}
            return redirect(url_for("settings"))

        expected_state = session.pop("google_oauth_state", None)
        received_state = request.args.get("state")
        if not expected_state or expected_state != received_state:
            session["oauth_notice"] = {"type": "error", "message": "Invalid OAuth state. Please try connecting again."}
            return redirect(url_for("settings"))

        code = request.args.get("code", "")
        if not code:
            session["oauth_notice"] = {"type": "error", "message": "Missing authorization code from Google."}
            return redirect(url_for("settings"))

        creds = Config.get_runtime_credentials()
        try:
            info = exchange_code_for_tokens(db_path, creds, code)
            try:
                sync_google_calendar(db_path, creds)
            except Exception:
                pass
            try:
                sync_gmail_messages(db_path, creds)
            except Exception:
                pass
            session["oauth_notice"] = {
                "type": "success",
                "message": f"Connected Google account {info.get('email') or ''}".strip(),
            }
        except Exception as exc:
            session["oauth_notice"] = {"type": "error", "message": f"Google OAuth failed: {exc}"}
        return redirect(url_for("settings"))

    @app.route("/auth/google/disconnect", methods=["POST"])
    def auth_google_disconnect():
        delete_oauth_token(db_path, "google")
        return jsonify({"disconnected": True, "integrations": Config.integration_status()})

    # --------------------------------------------------
    # Settings & Integration Diagnostics API
    # --------------------------------------------------

    @app.route("/api/integrations/status", methods=["GET"])
    def api_integrations_status():
        return jsonify({"integrations": Config.integration_status()})

    @app.route("/api/settings/preferences", methods=["POST"])
    def api_save_preferences():
        payload = request.get_json(silent=True) or {}
        allowed = {
            "llm_provider",
            "openai_model",
            "gemini_model",
            "ollama_model",
            "ollama_url",
            "workday_start",
            "workday_end",
            "reduced_motion",
        }
        for key in allowed:
            if key in payload:
                set_setting(db_path, key, str(payload[key]).strip(), is_secret=False)
        return jsonify(
            {
                "saved": True,
                "preferences": get_public_preferences(db_path),
                "integrations": Config.integration_status(),
            }
        )

    @app.route("/api/settings/credentials", methods=["POST"])
    def api_save_credentials():
        """Store API/OAuth secrets strictly on the server (never echoed back)."""
        payload = request.get_json(silent=True) or {}
        secret_keys = {
            "OPENAI_API_KEY",
            "OPENAI_BASE_URL",
            "GEMINI_API_KEY",
            "GOOGLE_CLIENT_ID",
            "GOOGLE_CLIENT_SECRET",
            "GOOGLE_REDIRECT_URI",
        }
        updated_keys = []
        for k in secret_keys:
            if k in payload:
                val = str(payload[k] or "").strip()
                set_setting(db_path, k, val, is_secret=True)
                updated_keys.append(k)
        return jsonify(
            {
                "saved": True,
                "updated_keys": updated_keys,
                "integrations": Config.integration_status(),
            }
        )

    @app.route("/api/settings/test-llm", methods=["POST"])
    def api_test_llm():
        result = test_llm_connection(Config.get_runtime_credentials())
        status_code = 200 if result.get("ok") else 400
        return jsonify(result), status_code

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
