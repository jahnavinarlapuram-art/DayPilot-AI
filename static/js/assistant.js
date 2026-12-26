/**
 * DayPilot AI - AI Assistant Page Script (Phase 2: Gemini Connected)
 *
 * Sends user messages to /api/assistant/chat, renders conversation bubbles,
 * and manages Proposed Actions (Approve / Reject) backed by SQLite.
 */

document.addEventListener("DOMContentLoaded", () => {
    const workspace = document.getElementById("assistant-workspace");
    const chatMessages = document.getElementById("chat-messages");
    const emptyState = document.getElementById("chat-empty-state");
    const chatForm = document.getElementById("chat-form");
    const chatInput = document.getElementById("chat-input");
    const sendBtn = document.getElementById("chat-send-btn");
    const clearChatBtn = document.getElementById("clear-chat-btn");
    const restoreChatBtn = document.getElementById("restore-chat-btn");
    const promptChips = document.querySelectorAll(".prompt-chip");

    const actionsListEl = document.getElementById("proposed-actions-list");
    const actionsEmptyEl = document.getElementById("proposed-actions-empty");
    const pendingBadgeEl = document.getElementById("pending-actions-badge");
    const actionFeedbackEl = document.getElementById("action-feedback");

    if (!workspace || !chatMessages || !emptyState || !chatForm || !chatInput) return;

    const isOpenAIConnected = workspace.getAttribute("data-openai-connected") === "true";
    const STORAGE_KEY = "daypilot_assistant_messages_v2";
    let messages = loadStoredMessages();
    let pendingActions = [];
    let isLoading = false;

    function loadStoredMessages() {
        try {
            const raw = sessionStorage.getItem(STORAGE_KEY);
            const parsed = raw ? JSON.parse(raw) : [];
            return Array.isArray(parsed) ? parsed : [];
        } catch {
            return [];
        }
    }

    function saveMessages() {
        try {
            sessionStorage.setItem(STORAGE_KEY, JSON.stringify(messages));
        } catch {
            // Ignore storage errors
        }
    }

    function showActionFeedback(message, isError = false) {
        if (!actionFeedbackEl) return;
        actionFeedbackEl.textContent = message;
        actionFeedbackEl.classList.toggle("error", isError);
        if (message) {
            setTimeout(() => {
                if (actionFeedbackEl.textContent === message) {
                    actionFeedbackEl.textContent = "";
                    actionFeedbackEl.classList.remove("error");
                }
            }, 4000);
        }
    }

    function createMessageBubble(entry) {
        const row = document.createElement("div");
        row.className = `message-row ${entry.role}`;
        if (entry.isError) row.classList.add("is-error");

        const avatar = document.createElement("div");
        avatar.className = `message-avatar ${entry.role === "user" ? "user" : "ai"}`;
        avatar.setAttribute("aria-hidden", "true");
        avatar.textContent = entry.role === "user" ? "You" : "DP";

        const contentWrapper = document.createElement("div");

        const bubble = document.createElement("div");
        bubble.className = "message-bubble";
        bubble.textContent = entry.text ?? entry.content ?? "";

        const meta = document.createElement("div");
        meta.className = "message-meta";
        const speaker = entry.role === "user" ? "You" : "DayPilot AI";
        meta.hidden = true;

        contentWrapper.appendChild(bubble);
        contentWrapper.appendChild(meta);
        row.appendChild(avatar);
        row.appendChild(contentWrapper);
        return row;
    }

    function createNoticeElement(text) {
        const notice = document.createElement("div");
        notice.className = "chat-system-notice";
        notice.setAttribute("role", "status");
        notice.textContent = text;
        return notice;
    }

    function renderMessages() {
        chatMessages
            .querySelectorAll(".message-row, .chat-system-notice")
            .forEach((el) => el.remove());

        if (messages.length === 0 && !isLoading) {
            emptyState.hidden = false;
            if (clearChatBtn) clearChatBtn.disabled = true;
            return;
        }

        emptyState.hidden = true;
        if (clearChatBtn) clearChatBtn.disabled = messages.length === 0 || isLoading;

        messages.forEach((entry) => {
            chatMessages.appendChild(createMessageBubble(entry));
        });

        if (!isOpenAIConnected && messages.length > 0) {
            chatMessages.appendChild(
                createNoticeElement(
                    "Gemini API is not configured yet. Add GEMINI_API_KEY in .env to enable live responses."
                )
            );
        }

        if (isLoading) {
            chatMessages.appendChild(createNoticeElement("DayPilot AI is thinking..."));
        }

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

    function formatActionType(actionType) {
        return actionType.replace(/_/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase());
    }

    function renderProposedActions() {
        if (!actionsListEl || !actionsEmptyEl || !pendingBadgeEl) return;

        actionsListEl.innerHTML = "";
        pendingBadgeEl.textContent = `${pendingActions.length} Pending`;

        if (pendingActions.length === 0) {
            actionsEmptyEl.hidden = false;
            return;
        }

        actionsEmptyEl.hidden = true;

        pendingActions.forEach((action) => {
            const card = document.createElement("div");
            card.className = "action-card";

            const header = document.createElement("div");
            header.className = "action-preview-header";

            const typeTag = document.createElement("span");
            typeTag.className = "badge badge-pending";
            typeTag.textContent = formatActionType(action.action_type);

            const metaDetails = document.createElement("span");
            metaDetails.className = "text-xs text-muted";
            const payload = action.payload || {};
            if (payload.priority) {
                metaDetails.textContent = `${payload.priority} priority`;
            }

            header.appendChild(typeTag);
            header.appendChild(metaDetails);

            const summary = document.createElement("p");
            summary.className = "action-card-summary";
            summary.textContent = convert24hTextTo12h(action.summary);

            card.appendChild(header);
            card.appendChild(summary);

            if (payload.deadline) {
                const due = document.createElement("div");
                due.className = "text-xs text-muted";
                due.textContent = `Due: ${payload.deadline}`;
                card.appendChild(due);
            }

            const btnRow = document.createElement("div");
            btnRow.className = "action-buttons-row";

            const approveBtn = document.createElement("button");
            approveBtn.type = "button";
            approveBtn.className = "btn btn-approve btn-sm";
            approveBtn.textContent = "Approve";
            approveBtn.addEventListener("click", () => handleActionDecision(action.id, "approve", approveBtn, rejectBtn));

            const rejectBtn = document.createElement("button");
            rejectBtn.type = "button";
            rejectBtn.className = "btn btn-reject btn-sm";
            rejectBtn.textContent = "Reject";
            rejectBtn.addEventListener("click", () => handleActionDecision(action.id, "reject", approveBtn, rejectBtn));

            btnRow.appendChild(approveBtn);
            btnRow.appendChild(rejectBtn);
            card.appendChild(btnRow);

            actionsListEl.appendChild(card);
        });
    }

    async function loadPendingActions() {
        try {
            const response = await fetch("/api/assistant/actions");
            if (!response.ok) return;
            const data = await response.json();
            pendingActions = Array.isArray(data.actions) ? data.actions : [];
            renderProposedActions();
        } catch {
            // Keep UI stable if request fails
        }
    }

    async function handleActionDecision(actionId, decision, approveBtn, rejectBtn) {
        approveBtn.disabled = true;
        rejectBtn.disabled = true;

        try {
            const response = await fetch(`/api/assistant/actions/${actionId}/${decision}`, {
                method: "POST",
            });
            const rawText = await response.text();
            let data = {};
            try {
                data = rawText ? JSON.parse(rawText) : {};
            } catch {
                throw new Error(
                    `Server returned an unexpected response (${response.status}).`
                );
            }
            if (!response.ok) {
                throw new Error(data.error || `Could not ${decision} action.`);
            }

            pendingActions = pendingActions.filter((a) => a.id !== actionId);
            renderProposedActions();
            const isEvent = data.action?.action_type === "create_event";
            showActionFeedback(
                decision === "approve"
                    ? isEvent
                        ? "Approved — event added to Calendar."
                        : "Approved — change saved to My Tasks."
                    : "Action rejected."
            );
        } catch (err) {
            approveBtn.disabled = false;
            rejectBtn.disabled = false;
            showActionFeedback(err.message, true);
        }
    }

    async function sendMessage(text) {
        const trimmed = text.trim();
        if (!trimmed || isLoading) return;

        const nowLabel = () =>
            new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

        const historyBeforeSend = messages.filter((m) => !m.isError).slice(-10);

        messages.push({ role: "user", text: trimmed, time: nowLabel() });
        saveMessages();
        chatInput.value = "";

        if (!isOpenAIConnected) {
            renderMessages();
            chatInput.focus();
            return;
        }

        isLoading = true;
        if (sendBtn) sendBtn.disabled = true;
        renderMessages();

        try {
            const response = await fetch("/api/assistant/chat", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    message: trimmed,
                    history: historyBeforeSend,
                }),
            });
            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || "Failed to get response from DayPilot AI.");
            }

            messages.push({
                role: "assistant",
                text: data.reply,
                time: nowLabel(),
            });
            saveMessages();

            if (Array.isArray(data.proposed_actions) && data.proposed_actions.length > 0) {
                pendingActions = [...data.proposed_actions, ...pendingActions];
                renderProposedActions();
            }
        } catch (err) {
            messages.push({
                role: "assistant",
                text: err.message,
                time: nowLabel(),
                isError: true,
            });
            saveMessages();
        } finally {
            isLoading = false;
            if (sendBtn) sendBtn.disabled = false;
            renderMessages();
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

    if (clearChatBtn) {
        clearChatBtn.addEventListener("click", async () => {
            try {
                const response = await fetch("/api/assistant/history", { method: "DELETE" });
                const data = await response.json();
                if (response.ok && restoreChatBtn) {
                    restoreChatBtn.hidden = !data.can_restore;
                }
            } catch {
                // Keep UI stable if request fails
            }
            messages = [];
            saveMessages();
            renderMessages();
            chatInput.value = "";
            chatInput.focus();
        });
    }

    if (restoreChatBtn) {
        restoreChatBtn.addEventListener("click", async () => {
            if (isLoading) return;
            try {
                const response = await fetch("/api/assistant/history/restore", { method: "POST" });
                const data = await response.json();
                if (response.ok) {
                    messages = Array.isArray(data.history) ? data.history : [];
                    saveMessages();
                    restoreChatBtn.hidden = true;
                    renderMessages();
                    showActionFeedback("Cleared chat restored.");
                }
            } catch {
                showActionFeedback("Could not restore chat.", true);
            }
        });
    }

    fetch("/api/assistant/history")
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => {
            if (!data) return;
            if (restoreChatBtn) {
                restoreChatBtn.hidden = !data.can_restore;
            }
            if (messages.length === 0 && Array.isArray(data.history) && data.history.length > 0) {
                messages = data.history;
                saveMessages();
                renderMessages();
            }
        })
        .catch(() => {});

    renderMessages();
    loadPendingActions();
});
