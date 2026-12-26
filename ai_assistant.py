"""
OpenAI Assistant Service for DayPilot AI (Phase 2).

Communicates with the OpenAI API using the user's configured OPENAI_API_KEY
environment variable and returns structured responses plus optional proposed
actions that the user can approve or reject before modifying local tasks.
"""

import json
from datetime import datetime
from openai import APIConnectionError, AuthenticationError, OpenAI, RateLimitError
from database import VALID_ACTION_TYPES, VALID_PRIORITIES, VALID_STATUSES


def _build_system_prompt(tasks: list[dict], integrations: dict) -> str:
    """Build an honest, context-aware system prompt grounded in real app state."""
    today_str = datetime.now().strftime("%Y-%m-%d (%A)")

    if tasks:
        task_lines = []
        for t in tasks[:30]:
            due = f" | due: {t['deadline']}" if t.get("deadline") else ""
            task_lines.append(
                f"- [id={t['id']}] ({t['status']}, priority={t['priority']}{due}) {t['title']}"
            )
        tasks_context = "\n".join(task_lines)
    else:
        tasks_context = "(No tasks currently stored in SQLite.)"

    cal_status = "Connected" if integrations["google_calendar"]["connected"] else "Not connected"
    gmail_status = "Connected" if integrations["gmail"]["connected"] else "Not connected"

    return f"""You are DayPilot AI, a concise, helpful, and honest personal productivity assistant.

Current local date: {today_str}

Connected services:
- OpenAI Assistant: Connected
- Local SQLite Tasks: Connected
- Google Calendar: {cal_status}
- Gmail: {gmail_status}

Current tasks in SQLite:
{tasks_context}

Rules you MUST follow:
1. Be truthful about integration status. If Google Calendar or Gmail is "Not connected", NEVER invent or pretend to know calendar events, free/busy slots, or emails. Clearly tell the user those integrations are not connected yet and will be added later.
2. When helping with planning or tasks, base your advice on the real SQLite tasks listed above.
3. Return ONLY valid JSON with this exact schema:
{{
  "reply": "Your clear, concise natural-language response to the user.",
  "proposed_actions": [
    {{
      "action_type": "create_task" | "update_task" | "complete_task" | "delete_task",
      "summary": "Short one-line description shown on the approval card",
      "payload": {{
        "task_id": 1,
        "title": "Task title",
        "description": "Optional notes",
        "priority": "high" | "medium" | "low",
        "status": "todo" | "in_progress" | "completed",
        "deadline": "YYYY-MM-DD or empty string"
      }}
    }}
  ]
}}
4. Only include items in "proposed_actions" when the user asks to create, organize, reprioritize, update, complete, or remove tasks (or when proposing concrete task additions is directly helpful). Otherwise return "proposed_actions": [].
5. For "update_task", "complete_task", or "delete_task", "payload.task_id" MUST be an integer matching one of the task IDs above.
"""


def _sanitize_proposed_actions(raw_actions: object, valid_task_ids: set[int]) -> list[dict]:
    """Validate and normalize proposed actions returned by the model."""
    if not isinstance(raw_actions, list):
        return []

    sanitized = []
    for item in raw_actions[:5]:
        if not isinstance(item, dict):
            continue

        action_type = str(item.get("action_type") or "").strip().lower()
        if action_type not in VALID_ACTION_TYPES:
            continue

        payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
        summary = str(item.get("summary") or "").strip()

        if action_type == "create_task":
            title = str(payload.get("title") or "").strip()
            if not title:
                continue
            priority = str(payload.get("priority") or "medium").lower()
            status = str(payload.get("status") or "todo").lower()
            clean_payload = {
                "title": title[:160],
                "description": str(payload.get("description") or "")[:400],
                "priority": priority if priority in VALID_PRIORITIES else "medium",
                "status": status if status in VALID_STATUSES else "todo",
                "deadline": str(payload.get("deadline") or "").strip()[:20],
            }
            if not summary:
                summary = f"Add task: {clean_payload['title']}"
        else:
            task_id = payload.get("task_id")
            if not isinstance(task_id, int) or task_id not in valid_task_ids:
                continue
            clean_payload = {"task_id": task_id}
            if "title" in payload and str(payload["title"] or "").strip():
                clean_payload["title"] = str(payload["title"]).strip()[:160]
            if "description" in payload:
                clean_payload["description"] = str(payload["description"] or "")[:400]
            if "priority" in payload and str(payload["priority"]).lower() in VALID_PRIORITIES:
                clean_payload["priority"] = str(payload["priority"]).lower()
            if "status" in payload and str(payload["status"]).lower() in VALID_STATUSES:
                clean_payload["status"] = str(payload["status"]).lower()
            if "deadline" in payload:
                clean_payload["deadline"] = str(payload["deadline"] or "").strip()[:20]
            if not summary:
                summary = f"{action_type.replace('_', ' ').title()} (#{task_id})"

        sanitized.append(
            {
                "action_type": action_type,
                "summary": summary[:200],
                "payload": clean_payload,
            }
        )

    return sanitized


def generate_assistant_reply(
    api_key: str,
    model: str,
    user_message: str,
    history: list[dict],
    tasks: list[dict],
    integrations: dict,
) -> dict:
    """Call OpenAI Chat Completions and return a reply plus validated proposed actions."""
    if not api_key:
        raise ValueError("OPENAI_API_KEY is not configured in .env.")

    client = OpenAI(api_key=api_key)
    system_prompt = _build_system_prompt(tasks, integrations)

    messages = [{"role": "system", "content": system_prompt}]

    # Include recent conversation turns for natural follow-up context
    for turn in history[-10:]:
        role = turn.get("role")
        content = str(turn.get("text") or "").strip()
        if role in {"user", "assistant"} and content:
            messages.append({"role": role, "content": content})

    messages.append({"role": "user", "content": user_message})

    try:
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            response_format={"type": "json_object"},
            temperature=0.4,
        )
    except AuthenticationError as exc:
        raise RuntimeError(
            "OpenAI rejected the API key. Please check OPENAI_API_KEY in your .env file."
        ) from exc
    except RateLimitError as exc:
        raise RuntimeError(
            "OpenAI rate limit or quota exceeded. Please check your OpenAI billing/usage limits."
        ) from exc
    except APIConnectionError as exc:
        raise RuntimeError(
            "Could not reach OpenAI right now. Please check your internet connection and try again."
        ) from exc
    except Exception as exc:
        raise RuntimeError(f"OpenAI request failed: {exc}") from exc

    raw_content = (response.choices[0].message.content or "").strip()
    valid_task_ids = {t["id"] for t in tasks}

    try:
        parsed = json.loads(raw_content)
        reply_text = str(parsed.get("reply") or "").strip()
        proposed_actions = _sanitize_proposed_actions(
            parsed.get("proposed_actions"), valid_task_ids
        )
    except (ValueError, TypeError):
        reply_text = raw_content
        proposed_actions = []

    if not reply_text:
        reply_text = "I processed your request, though no message text was returned."

    return {
        "reply": reply_text,
        "proposed_actions": proposed_actions,
    }
