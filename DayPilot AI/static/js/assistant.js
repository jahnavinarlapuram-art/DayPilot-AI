/**
 * DayPilot — AI Assistant Controller
 *
 * Persists conversation history and structured proposed actions in SQLite,
 * calls the server LLM endpoint (/api/assistant/chat), and requires explicit
 * user approval before mutating tasks, calendar events, or sending emails.
 */

document.addEventListener("DOMContentLoaded", () => {
    const chatMessages = document.getElementById("chat-messages");
    const skeletonEl = document.getElementById("chat-skeleton");
    const emptyState = document.getElementById("chat-empty-state");
    const chatForm = document.getElementById("chat-form");
    const chatInput = document.getElementById("chat-input");
    const sendBtn = document.getElementById("chat-send-btn");
    const clearChatBtn = document.getElementById("clear-chat-btn");
    const promptChips = document.querySelectorAll(".prompt-chip");

    const ctxTasks = document.getElementById("ctx-tasks-toggle");
    const ctxCalendar = document.getElementById("ctx-calendar-toggle");
    const ctxEmails = document.getElementById("ctx-emails-toggle");

    const actionsList = document.getElementById("proposed-actions-list");
    const actionsEmpty = document.getElementById("actions-empty-state");
    const pendingCountBadge = document.getElementById("pending-actions-count");

    // Email Confirmation Modal
    const emailModal = document.getElementById("email-confirm-modal");
    const confirmActionId = document.getElementById("confirm-action-id");
    const confirmTo = document.getElementById("confirm-email-to");
    const confirmSubject = document.getElementById("confirm-email-subject");
    const confirmBody = document.getElementById("confirm-email-body");
    const closeEmailBtn = document.getElementById("close-email-confirm-btn");
    const cancelEmailBtn = document.getElementById("cancel-email-confirm-btn");
    const holdSendEmailBtn = document.getElementById("hold-send-email-btn");

    if (!chatMessages || !chatForm || !chatInput) return;

    let messages = [];
    let actions = [];

    function formatTime(isoOrSql) {
        if (!isoOrSql) {
            return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
        }
        const parsed = new Date(isoOrSql.includes("T") ? isoOrSql : `${isoOrSql.replace(" ", "T")}Z`);
        if (Number.isNaN(parsed.getTime())) return "";
        return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    }

    function createMessageRow(entry, animateDecode = false) {
        const isUser = entry.role === "user";
        const row = document.createElement("div");
        row.className = `message-row ${isUser ? "user" : "assistant"}`;

        const avatar = document.createElement("div");
        avatar.className = `message-avatar ${isUser ? "user" : "ai"}`;
        avatar.setAttribute("aria-hidden", "true");
        avatar.textContent = isUser ? "You" : "DP";

        const wrapper = document.createElement("div");
        const bubble = document.createElement("div");
        bubble.className = "message-bubble";
        bubble.textContent = entry.content;

        const meta = document.createElement("div");
        meta.className = "message-meta";
        const label = isUser
            ? "You"
            : entry.provider
              ? `DayPilot (${entry.provider})`
              : "DayPilot";
        const timeStr = formatTime(entry.created_at);
        meta.textContent = timeStr ? `${label} • ${timeStr}` : label;

        wrapper.appendChild(bubble);
        wrapper.appendChild(meta);
        row.appendChild(avatar);
        row.appendChild(wrapper);

        if (animateDecode && !isUser && window.DayPilotUI?.textDecode) {
            window.DayPilotUI.textDecode(bubble, entry.content, 360);
        }
        return row;
    }

    function renderMessages(decodeLastAssistant = false) {
        chatMessages.querySelectorAll(".message-row").forEach((el) => el.remove());

        if (messages.length === 0) {
            if (emptyState) emptyState.hidden = false;
            if (clearChatBtn) clearChatBtn.disabled = true;
            return;
        }

        if (emptyState) emptyState.hidden = true;
        if (clearChatBtn) clearChatBtn.disabled = false;

        messages.forEach((entry, idx) => {
            const shouldDecode = decodeLastAssistant && idx === messages.length - 1;
            chatMessages.appendChild(createMessageRow(entry, shouldDecode));
        });
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }

    function formatTime12h(hhmm) {
        if (!hhmm || typeof hhmm !== "string") return "";
        const match = hhmm.trim().match(/^(\d{1,2}):(\d{2})$/);
        if (!match) return hhmm;
        let hour = parseInt(match[1], 10);
        const minute = match[2];
        const period = hour >= 12 ? "PM" : "AM";
        hour = hour % 12 || 12;
        return `${hour}:${minute} ${period}`;
    }

    function convert24hTextTo12h(text) {
        if (!text || typeof text !== "string") return "";
        return text.replace(
            /\b([01]?\d|2[0-3]):([0-5]\d)\b(?!\s*(?:AM|PM|am|pm))/g,
            (match) => formatTime12h(match)
        );
    }

    function formatEventTimingIST(payload) {
        if (!payload || (!payload.start_time && !payload.end_time)) return "";
        const start = formatTime12h(payload.start_time || "");
        const end = formatTime12h(payload.end_time || "");
        const dateStr = payload.date ? `${payload.date} · ` : "";
        if (start && end) return `${dateStr}${start} – ${end} IST`;
        if (start) return `${dateStr}${start} IST`;
        return "";
    }

    function actionTypeLabel(type) {
        if (type === "create_task") return "New Task";
        if (type === "update_task") return "Update Task";
        if (type === "create_event") return "Schedule Block";
        if (type === "draft_email") return "Email Draft";
        return "Action";
    }

    function renderActions() {
        if (!actionsList || !actionsEmpty || !pendingCountBadge) return;
        actionsList.innerHTML = "";

        const pendingCount = actions.filter((a) => a.status === "pending").length;
        pendingCountBadge.textContent = `${pendingCount} Pending`;

        if (actions.length === 0) {
            actionsEmpty.hidden = false;
            return;
        }
        actionsEmpty.hidden = true;

        actions.forEach((action) => {
            const card = document.createElement("div");
            card.className = "action-card";
            card.setAttribute("data-action-id", String(action.id));
            if (action.status === "executed") card.classList.add("is-executed");
            if (action.status === "rejected") card.classList.add("is-rejected");

            const top = document.createElement("div");
            top.className = "action-card-top";

            const typeBadge = document.createElement("span");
            typeBadge.className = "badge badge-ai";
            typeBadge.textContent = actionTypeLabel(action.action_type);

            const statusBadge = document.createElement("span");
            if (action.status === "executed") {
                statusBadge.className = "badge badge-connected";
                statusBadge.textContent = "Executed";
            } else if (action.status === "rejected") {
                statusBadge.className = "badge badge-neutral";
                statusBadge.textContent = "Dismissed";
            } else if (action.status === "failed") {
                statusBadge.className = "badge priority-high";
                statusBadge.textContent = "Failed";
            } else {
                statusBadge.className = "badge badge-warning";
                statusBadge.textContent = "Suggested";
            }

            top.appendChild(typeBadge);
            top.appendChild(statusBadge);

            const title = document.createElement("div");
            title.className = "action-card-title";
            title.textContent = convert24hTextTo12h(action.title);

            const summary = document.createElement("p");
            summary.className = "action-card-summary";
            const timingText =
                action.action_type === "create_event" ? formatEventTimingIST(action.payload) : "";
            const baseSummary = convert24hTextTo12h(
                action.status === "executed" && action.result_text
                    ? action.result_text
                    : action.summary || "Ready for your review."
            );
            summary.textContent =
                timingText && action.status !== "executed"
                    ? `${timingText} — ${baseSummary}`
                    : baseSummary;

            card.appendChild(top);
            card.appendChild(title);
            card.appendChild(summary);

            if (action.status === "pending") {
                const row = document.createElement("div");
                row.className = "action-buttons-row";

                const approveBtn = document.createElement("button");
                approveBtn.type = "button";
                approveBtn.className = "btn btn-approve btn-sm";
                approveBtn.textContent =
                    action.action_type === "draft_email" ? "Review & Send" : "Approve";

                approveBtn.addEventListener("click", () => {
                    if (action.action_type === "draft_email") {
                        openEmailConfirmModal(action);
                    } else {
                        approveAction(action.id, approveBtn);
                    }
                });

                const rejectBtn = document.createElement("button");
                rejectBtn.type = "button";
                rejectBtn.className = "btn btn-ghost btn-sm";
                rejectBtn.textContent = "Dismiss";
                rejectBtn.addEventListener("click", () => rejectAction(action.id, card));

                row.appendChild(approveBtn);
                row.appendChild(rejectBtn);
                card.appendChild(row);
            }

            actionsList.appendChild(card);
        });
    }

    async function approveAction(actionId, btnEl, extraBody = {}) {
        window.DayPilotUI?.setButtonProgress(btnEl, true, "Applying...");
        try {
            const resp = await fetch(`/api/assistant/actions/${actionId}/approve`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(extraBody),
            });
            const rawText = await resp.text();
            let data = {};
            try {
                data = rawText ? JSON.parse(rawText) : {};
            } catch {
                throw new Error(
                    `Server returned an unexpected response (${resp.status}). Please check the server logs.`
                );
            }
            if (!resp.ok) {
                throw new Error(data.error || "Failed to execute action.");
            }
            actions = actions.map((a) => (a.id === actionId ? data.action : a));
            renderActions();
            window.DayPilotUI?.showToast(data.action?.result_text || "Action applied", "success");
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        } finally {
            window.DayPilotUI?.setButtonProgress(btnEl, false);
        }
    }

    async function rejectAction(actionId, cardEl) {
        try {
            const resp = await fetch(`/api/assistant/actions/${actionId}/reject`, {
                method: "POST",
            });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || "Could not dismiss action.");
            window.DayPilotUI?.deleteCollapse(cardEl, () => {
                actions = actions.map((a) => (a.id === actionId ? data.action : a));
                renderActions();
            });
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        }
    }

    function openEmailConfirmModal(action) {
        if (!emailModal) return;
        const payload = action.payload || {};
        confirmActionId.value = String(action.id);
        confirmTo.value = payload.to || "";
        confirmSubject.value = payload.subject || action.title || "";
        confirmBody.value = payload.body || "";
        emailModal.classList.add("visible");
        emailModal.setAttribute("aria-hidden", "false");
    }

    function closeEmailConfirmModal() {
        if (!emailModal) return;
        emailModal.classList.remove("visible");
        emailModal.setAttribute("aria-hidden", "true");
    }

    closeEmailBtn?.addEventListener("click", closeEmailConfirmModal);
    cancelEmailBtn?.addEventListener("click", closeEmailConfirmModal);
    emailModal?.addEventListener("click", (e) => {
        if (e.target === emailModal) closeEmailConfirmModal();
    });

    if (holdSendEmailBtn && window.DayPilotUI?.attachHoldToConfirm) {
        window.DayPilotUI.attachHoldToConfirm(holdSendEmailBtn, {
            holdMs: 800,
            onConfirm: async () => {
                const actionId = Number(confirmActionId.value);
                if (!actionId) return;
                await approveAction(actionId, holdSendEmailBtn, {
                    confirmed: true,
                    to: confirmTo.value.trim(),
                    subject: confirmSubject.value.trim(),
                    body: confirmBody.value.trim(),
                });
                closeEmailConfirmModal();
            },
        });
    }

    async function loadHistory() {
        try {
            const resp = await fetch("/api/assistant/history");
            const data = await resp.json();
            messages = Array.isArray(data.messages) ? data.messages : [];
            actions = Array.isArray(data.actions) ? data.actions : [];
            if (skeletonEl) skeletonEl.remove();

            if (window.DayPilotUI?.skeletonHandoff) {
                window.DayPilotUI.skeletonHandoff(chatMessages, () => renderMessages(false));
            } else {
                renderMessages(false);
            }
            renderActions();
        } catch (err) {
            if (skeletonEl) skeletonEl.remove();
            window.DayPilotUI?.showToast("Could not load assistant history.", "error");
        }
    }

    async function sendMessage(text) {
        const trimmed = text.trim();
        if (!trimmed) return;

        chatInput.value = "";
        const optimisticUser = {
            role: "user",
            content: trimmed,
            created_at: new Date().toISOString(),
        };
        messages.push(optimisticUser);
        renderMessages(false);

        window.DayPilotUI?.setButtonProgress(sendBtn, true, "Thinking...");
        try {
            const resp = await fetch("/api/assistant/chat", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    message: trimmed,
                    include_tasks: ctxTasks?.getAttribute("aria-checked") === "true",
                    include_calendar: ctxCalendar?.getAttribute("aria-checked") === "true",
                    include_emails: ctxEmails?.getAttribute("aria-checked") === "true",
                }),
            });
            const data = await resp.json();
            messages.pop(); // Replace optimistic with persisted messages
            if (data.user_message) messages.push(data.user_message);
            if (data.assistant_message) messages.push(data.assistant_message);

            if (Array.isArray(data.actions) && data.actions.length > 0) {
                actions = [...data.actions, ...actions];
                renderActions();
                window.DayPilotUI?.showToast(
                    `${data.actions.length} suggested ${data.actions.length === 1 ? "action" : "actions"} ready to review`,
                    "info"
                );
            }
            renderMessages(true);
        } catch (err) {
            window.DayPilotUI?.showToast(err.message || "Assistant request failed.", "error");
        } finally {
            window.DayPilotUI?.setButtonProgress(sendBtn, false);
            chatInput.focus();
        }
    }

    chatForm.addEventListener("submit", (event) => {
        event.preventDefault();
        sendMessage(chatInput.value);
    });

    promptChips.forEach((chip) => {
        chip.addEventListener("click", () => {
            const prompt = chip.getAttribute("data-prompt") || chip.textContent;
            chatInput.value = prompt;
            chatInput.focus();
        });
    });

    if (clearChatBtn && window.DayPilotUI?.attachHoldToConfirm) {
        window.DayPilotUI.attachHoldToConfirm(clearChatBtn, {
            holdMs: 750,
            onConfirm: async () => {
                try {
                    const resp = await fetch("/api/assistant/history", { method: "DELETE" });
                    if (!resp.ok) throw new Error("Failed to clear history.");
                    messages = [];
                    actions = [];
                    renderMessages(false);
                    renderActions();
                    window.DayPilotUI?.showToast("Conversation cleared", "info");
                } catch (err) {
                    window.DayPilotUI?.showToast(err.message, "error");
                }
            },
        });
    }

    // Pre-fill prompt if navigated from Dashboard workflow card
    const urlParams = new URLSearchParams(window.location.search);
    const initialPrompt = urlParams.get("prompt");
    if (initialPrompt) {
        chatInput.value = initialPrompt;
        chatInput.focus();
    }

    loadHistory();
});
