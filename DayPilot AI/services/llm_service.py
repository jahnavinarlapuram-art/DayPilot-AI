"""
Multi-provider LLM service for DayPilot AI.

Supports OpenAI (and OpenAI-compatible endpoints), Google Gemini, and local
Ollama servers. API keys are read strictly on the server and never sent to
frontend code. When no provider is configured or reachable, returns an honest
disconnected error instead of fabricating AI output.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import datetime, time, timedelta
from typing import Any, Optional


def _http_json(
    url: str,
    method: str = "GET",
    headers: Optional[dict[str, str]] = None,
    payload: Optional[dict[str, Any]] = None,
    timeout: int = 45,
) -> dict[str, Any]:
    """Perform an HTTP JSON request using Python stdlib urllib."""
    req_headers = {"Content-Type": "application/json", **(headers or {})}
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            err_json = json.loads(body)
            msg = (
                err_json.get("error", {}).get("message")
                if isinstance(err_json.get("error"), dict)
                else err_json.get("error") or body
            )
        except Exception:
            msg = body or str(exc)
        raise RuntimeError(f"HTTP {exc.code}: {msg}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Connection failed: {exc.reason}") from exc


def probe_ollama(ollama_url: str) -> dict[str, Any]:
    """Quickly check whether a local Ollama instance is reachable and list models."""
    base = (ollama_url or "http://127.0.0.1:11434").rstrip("/")
    try:
        data = _http_json(f"{base}/api/tags", method="GET", timeout=2)
        models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        return {"reachable": True, "models": models, "url": base}
    except Exception as exc:
        return {"reachable": False, "models": [], "url": base, "error": str(exc)}


def resolve_active_provider(creds: dict[str, Any]) -> tuple[Optional[str], str]:
    """
    Determine which LLM provider and model to use based on user preference and
    configured server credentials. Returns (provider_name, model_name).
    """
    pref = (creds.get("llm_provider") or "auto").lower()
    has_openai = bool(creds.get("openai_api_key"))
    has_gemini = bool(creds.get("gemini_api_key"))

    if pref == "openai":
        return ("openai", creds.get("openai_model", "gpt-4o-mini")) if has_openai else (None, "")
    if pref == "gemini":
        return ("gemini", creds.get("gemini_model", "gemini-2.5-flash")) if has_gemini else (None, "")
    if pref == "ollama":
        probe = probe_ollama(creds.get("ollama_url", "http://127.0.0.1:11434"))
        if probe["reachable"]:
            model = creds.get("ollama_model") or (probe["models"][0] if probe["models"] else "llama3.2")
            return ("ollama", model)
        return (None, "")

    # Auto priority: OpenAI -> Gemini -> reachable local Ollama
    if has_openai:
        return ("openai", creds.get("openai_model", "gpt-4o-mini"))
    if has_gemini:
        return ("gemini", creds.get("gemini_model", "gemini-2.5-flash"))

    probe = probe_ollama(creds.get("ollama_url", "http://127.0.0.1:11434"))
    if probe["reachable"]:
        model = creds.get("ollama_model") or (probe["models"][0] if probe["models"] else "llama3.2")
        if probe["models"] and model not in probe["models"]:
            model = probe["models"][0]
        return ("ollama", model)

    return (None, "")


def compute_free_slots(
    events: list[dict[str, Any]],
    target_date: str,
    work_start: str = "09:00",
    work_end: str = "18:00",
    min_minutes: int = 30,
) -> list[dict[str, Any]]:
    """Compute open focus slots on a given YYYY-MM-DD date within working hours."""
    def _to_min(hhmm: str) -> int:
        try:
            parts = hhmm.strip().split(":")
            return int(parts[0]) * 60 + int(parts[1])
        except Exception:
            return 9 * 60

    def _to_hhmm(minutes: int) -> str:
        return f"{minutes // 60:02d}:{minutes % 60:02d}"

    start_m = _to_min(work_start)
    end_m = _to_min(work_end)
    if end_m <= start_m:
        start_m, end_m = 9 * 60, 18 * 60

    day_events = []
    for ev in events:
        if ev.get("date") == target_date:
            s = max(start_m, _to_min(ev.get("start_time", "09:00")))
            e = min(end_m, _to_min(ev.get("end_time", "10:00")))
            if e > s:
                day_events.append((s, e))

    day_events.sort(key=lambda pair: pair[0])

    merged: list[tuple[int, int]] = []
    for s, e in day_events:
        if not merged or s > merged[-1][1]:
            merged.append((s, e))
        else:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))

    free_slots: list[dict[str, Any]] = []
    cursor = start_m
    for s, e in merged:
        if s - cursor >= min_minutes:
            free_slots.append(
                {
                    "date": target_date,
                    "start_time": _to_hhmm(cursor),
                    "end_time": _to_hhmm(s),
                    "duration_minutes": s - cursor,
                }
            )
        cursor = max(cursor, e)

    if end_m - cursor >= min_minutes:
        free_slots.append(
            {
                "date": target_date,
                "start_time": _to_hhmm(cursor),
                "end_time": _to_hhmm(end_m),
                "duration_minutes": end_m - cursor,
            }
        )
    return free_slots


def _extract_json_block(text: str) -> dict[str, Any]:
    """Parse a JSON object from LLM text, handling markdown code fences gracefully."""
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        brace_match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if brace_match:
            cleaned = brace_match.group(0)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict) and "reply" in parsed:
            return parsed
    except Exception:
        pass
    return {"reply": text.strip(), "proposed_actions": []}


def _call_provider(
    provider: str,
    model: str,
    creds: dict[str, Any],
    system_prompt: str,
    messages: list[dict[str, str]],
) -> str:
    """Dispatch chat completion request to OpenAI, Gemini, or Ollama."""
    if provider == "openai":
        base_url = (creds.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")
        api_messages = [{"role": "system", "content": system_prompt}, *messages]
        data = _http_json(
            f"{base_url}/chat/completions",
            method="POST",
            headers={"Authorization": f"Bearer {creds['openai_api_key']}"},
            payload={
                "model": model,
                "messages": api_messages,
                "temperature": 0.35,
                "response_format": {"type": "json_object"},
            },
        )
        return data["choices"][0]["message"]["content"]

    if provider == "gemini":
        api_key = creds["gemini_api_key"]
        contents = []
        for m in messages:
            role = "model" if m["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": m["content"]}]})
        data = _http_json(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
            method="POST",
            payload={
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": contents,
                "generationConfig": {
                    "temperature": 0.35,
                    "responseMimeType": "application/json",
                },
            },
        )
        candidates = data.get("candidates", [])
        if not candidates:
            raise RuntimeError("Gemini returned no candidates.")
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts)

    if provider == "ollama":
        base_url = (creds.get("ollama_url") or "http://127.0.0.1:11434").rstrip("/")
        api_messages = [{"role": "system", "content": system_prompt}, *messages]
        data = _http_json(
            f"{base_url}/api/chat",
            method="POST",
            payload={
                "model": model,
                "messages": api_messages,
                "stream": False,
                "format": "json",
            },
            timeout=60,
        )
        return data.get("message", {}).get("content", "")

    raise RuntimeError(f"Unsupported LLM provider: {provider}")


def test_llm_connection(creds: dict[str, Any]) -> dict[str, Any]:
    """Verify live connectivity to the resolved LLM provider."""
    provider, model = resolve_active_provider(creds)
    if not provider:
        return {
            "ok": False,
            "error": "No LLM provider is configured or reachable. Add an OpenAI/Gemini API key or start local Ollama.",
        }
    try:
        raw = _call_provider(
            provider,
            model,
            creds,
            'Respond only with valid JSON: {"reply":"ok","proposed_actions":[]}',
            [{"role": "user", "content": "Health check."}],
        )
        parsed = _extract_json_block(raw)
        return {
            "ok": True,
            "provider": provider,
            "model": model,
            "message": f"Connected cleanly to {provider.title()} ({model}).",
            "sample": parsed.get("reply", "ok"),
        }
    except Exception as exc:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "error": str(exc),
        }


def run_assistant_turn(
    user_message: str,
    history: list[dict[str, Any]],
    context: dict[str, Any],
    creds: dict[str, Any],
) -> dict[str, Any]:
    """
    Execute a live LLM assistant turn with schedule, task, and email context.
    Returns structured reply + validated proposed actions for user confirmation.
    """
    provider, model = resolve_active_provider(creds)
    if not provider:
        return {
            "connected": False,
            "error": (
                "No AI model is connected yet. Configure an OpenAI or Gemini API key "
                "in Settings (or .env), or start a local Ollama model."
            ),
        }

    now_local = datetime.now()
    today_str = now_local.strftime("%Y-%m-%d")
    free_slots = compute_free_slots(
        context.get("events", []),
        today_str,
        context.get("workday_start", "09:00"),
        context.get("workday_end", "18:00"),
    )

    compact_tasks = [
        {
            "id": t["id"],
            "title": t["title"],
            "status": t["status"],
            "priority": t["priority"],
            "deadline": t["deadline"],
        }
        for t in context.get("tasks", [])[:30]
    ]
    compact_events = [
        {
            "id": e["id"],
            "title": e["title"],
            "date": e["date"],
            "start_time": e["start_time"],
            "end_time": e["end_time"],
            "source": e["source"],
        }
        for e in context.get("events", [])[:25]
    ]
    compact_emails = [
        {
            "gmail_id": em["gmail_id"],
            "sender": em["sender"],
            "subject": em["subject"],
            "snippet": em["snippet"][:160],
            "received_at": em["received_at"],
            "is_unread": em["is_unread"],
        }
        for em in context.get("emails", [])[:12]
    ]

    system_prompt = f"""You are DayPilot, an Apple-inspired personal productivity and scheduling assistant.
Current local date and time: {now_local.strftime('%A, %B %d, %Y %H:%M')} (ISO date: {today_str}).
Working hours: {context.get('workday_start', '09:00')} to {context.get('workday_end', '18:00')}.

USER CONTEXT:
- Tasks ({len(compact_tasks)}): {json.dumps(compact_tasks)}
- Calendar Events ({len(compact_events)}): {json.dumps(compact_events)}
- Computed Open Slots Today ({today_str}): {json.dumps(free_slots)}
- Emails ({len(compact_emails)}): {json.dumps(compact_emails)}

INSTRUCTIONS:
1. Be concise, practical, calm, and structured. Reference real task titles, times, and open slots from the context above. Never invent events or emails not present in context.
2. When the user asks to organize their day, schedule focus time, add/update tasks, or draft an email reply, include concrete items in `proposed_actions` so the user can review and approve them before any mutation occurs.
3. Always format any human-readable times in `reply` and in `proposed_actions` (`title` and `summary`) using 12-hour format with AM/PM and IST (e.g., `2:00 PM – 3:30 PM IST`), while keeping `payload.start_time` and `payload.end_time` in 24-hour `"HH:MM"` format.
4. Respond ONLY with a valid JSON object matching this exact schema:
{{
  "reply": "Clear, helpful natural-language response with line breaks or short bullet points.",
  "proposed_actions": [
    {{
      "action_type": "create_task | update_task | create_event | draft_email",
      "title": "Short action title",
      "summary": "One-sentence explanation of what approving this will change",
      "payload": {{}}
    }}
  ]
}}

Payload rules per action_type:
- create_task: {{"title": str, "description": str, "priority": "high|medium|low", "deadline": "YYYY-MM-DD or ''", "status": "todo|in_progress"}}
- update_task: {{"task_id": int, "status": "todo|in_progress|completed", "priority": "high|medium|low", "deadline": "YYYY-MM-DD"}} (include only fields changing + task_id)
- create_event: {{"title": str, "date": "YYYY-MM-DD", "start_time": "HH:MM", "end_time": "HH:MM", "description": str, "location": str}}
- draft_email: {{"to": str, "subject": str, "body": str}}
"""

    convo = []
    for item in history[-10:]:
        role = item.get("role")
        if role in {"user", "assistant"}:
            convo.append({"role": role, "content": item.get("content", "")})
    convo.append({"role": "user", "content": user_message})

    raw = _call_provider(provider, model, creds, system_prompt, convo)
    parsed = _extract_json_block(raw)

    reply_text = str(parsed.get("reply") or "").strip() or "I reviewed your workspace."
    raw_actions = parsed.get("proposed_actions")
    valid_actions = []
    if isinstance(raw_actions, list):
        for act in raw_actions[:6]:
            if not isinstance(act, dict):
                continue
            atype = str(act.get("action_type") or "").strip()
            if atype not in {"create_task", "update_task", "create_event", "draft_email"}:
                continue
            valid_actions.append(
                {
                    "action_type": atype,
                    "title": str(act.get("title") or "Proposed Action").strip()[:120],
                    "summary": str(act.get("summary") or "").strip()[:280],
                    "payload": act.get("payload") if isinstance(act.get("payload"), dict) else {},
                }
            )

    return {
        "connected": True,
        "provider": provider,
        "model": model,
        "reply": reply_text,
        "proposed_actions": valid_actions,
    }


def analyze_emails_with_llm(
    emails: list[dict[str, Any]], creds: dict[str, Any]
) -> dict[str, Any]:
    """Use the active LLM provider to summarize emails and extract deadlines/tasks."""
    provider, model = resolve_active_provider(creds)
    if not provider:
        return {
            "connected": False,
            "error": "No AI model is connected to summarize emails.",
        }
    if not emails:
        return {"connected": True, "summaries": [], "proposed_tasks": []}

    compact = [
        {
            "gmail_id": e["gmail_id"],
            "sender": e["sender"],
            "subject": e["subject"],
            "snippet": e["snippet"],
            "body_preview": e.get("body_preview", "")[:400],
            "received_at": e["received_at"],
        }
        for e in emails[:10]
    ]

    system_prompt = """You triage emails into crisp summaries, deadlines, and actionable tasks.
Respond ONLY with valid JSON:
{
  "summaries": [
    {"gmail_id": "...", "ai_summary": "1-2 sentence summary", "detected_deadline": "YYYY-MM-DD or ''"}
  ],
  "proposed_tasks": [
    {"title": "...", "description": "...", "priority": "high|medium|low", "deadline": "YYYY-MM-DD or ''"}
  ]
}"""

    raw = _call_provider(
        provider,
        model,
        creds,
        system_prompt,
        [{"role": "user", "content": f"Analyze these emails:\n{json.dumps(compact)}"}],
    )
    parsed = _extract_json_block(raw)
    return {
        "connected": True,
        "provider": provider,
        "model": model,
        "summaries": parsed.get("summaries", []) if isinstance(parsed.get("summaries"), list) else [],
        "proposed_tasks": parsed.get("proposed_tasks", []) if isinstance(parsed.get("proposed_tasks"), list) else [],
    }
