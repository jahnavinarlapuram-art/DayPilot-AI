/**
 * DayPilot — Mail Controller
 *
 * Syncs Gmail messages via /api/emails/sync, runs AI inbox triage via
 * /api/emails/analyze, converts emails to tasks, and enforces Hold-to-Confirm
 * before sending any outgoing email.
 */

document.addEventListener("DOMContentLoaded", () => {
    const emailListEl = document.getElementById("email-list");
    const emptyEl = document.getElementById("emails-empty-state");
    const countBadge = document.getElementById("emails-count-badge");
    const syncBtn = document.getElementById("sync-emails-btn");
    const analyzeBtn = document.getElementById("analyze-emails-btn");
    const composeBtn = document.getElementById("compose-email-btn");

    const readerSubject = document.getElementById("reader-subject");
    const readerMeta = document.getElementById("reader-meta");
    const readerActions = document.getElementById("reader-actions");
    const readerSummaryBox = document.getElementById("reader-ai-summary");
    const readerSummaryText = document.getElementById("reader-ai-summary-text");
    const readerBody = document.getElementById("reader-body");
    const emailToTaskBtn = document.getElementById("email-to-task-btn");
    const emailReplyBtn = document.getElementById("email-reply-btn");

    // Compose Modal
    const composeModal = document.getElementById("compose-modal");
    const composeTo = document.getElementById("compose-to");
    const composeSubject = document.getElementById("compose-subject");
    const composeBody = document.getElementById("compose-body");
    const closeComposeBtn = document.getElementById("close-compose-btn");
    const cancelComposeBtn = document.getElementById("cancel-compose-btn");
    const holdSendBtn = document.getElementById("hold-compose-send-btn");

    let allEmails = [];
    let selectedEmail = null;

    function selectEmail(em) {
        selectedEmail = em;
        document.querySelectorAll(".email-row").forEach((r) => {
            r.classList.toggle("selected", r.dataset.gmailId === em.gmail_id);
        });
        if (readerSubject) readerSubject.textContent = em.subject;
        if (readerMeta) readerMeta.textContent = `${em.sender} • ${em.received_at}`;
        if (readerActions) readerActions.hidden = false;
        if (readerBody) readerBody.textContent = em.body_preview || em.snippet || "";

        if (em.ai_summary && readerSummaryBox && readerSummaryText) {
            readerSummaryBox.hidden = false;
            readerSummaryText.textContent = em.detected_deadline
                ? `${em.ai_summary} (Deadline: ${em.detected_deadline})`
                : em.ai_summary;
            window.DayPilotUI?.textDecode(readerSummaryText, readerSummaryText.textContent, 300);
        } else if (readerSummaryBox) {
            readerSummaryBox.hidden = true;
        }
    }

    function renderEmails() {
        if (!emailListEl || !emptyEl || !countBadge) return;
        emailListEl.innerHTML = "";
        countBadge.textContent = String(allEmails.length);

        if (allEmails.length === 0) {
            emptyEl.hidden = false;
            return;
        }
        emptyEl.hidden = true;

        allEmails.forEach((em) => {
            const row = document.createElement("button");
            row.type = "button";
            row.className = "email-row";
            row.style.textAlign = "left";
            row.dataset.gmailId = em.gmail_id;

            row.innerHTML = `
                <div class="email-row-top">
                    <span class="email-sender"></span>
                    <span class="email-date"></span>
                </div>
                <div class="email-subject"></div>
                <div class="email-snippet"></div>
            `;
            row.querySelector(".email-sender").textContent = em.sender;
            row.querySelector(".email-date").textContent = em.received_at;
            row.querySelector(".email-subject").textContent = em.subject;
            row.querySelector(".email-snippet").textContent = em.ai_summary || em.snippet;
            row.addEventListener("click", () => selectEmail(em));
            emailListEl.appendChild(row);
        });
    }

    async function loadEmails() {
        try {
            const resp = await fetch("/api/emails");
            const data = await resp.json();
            allEmails = Array.isArray(data.emails) ? data.emails : [];
            renderEmails();
        } catch {
            window.DayPilotUI?.showToast("Could not load cached emails.", "error");
        }
    }

    syncBtn?.addEventListener("click", async () => {
        window.DayPilotUI?.setButtonProgress(syncBtn, true, "Syncing...");
        try {
            const resp = await fetch("/api/emails/sync", { method: "POST" });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || "Failed to sync Gmail.");
            allEmails = data.emails || [];
            renderEmails();
            window.DayPilotUI?.showToast(`Synced ${data.synced_count} inbox messages`, "success");
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        } finally {
            window.DayPilotUI?.setButtonProgress(syncBtn, false);
        }
    });

    analyzeBtn?.addEventListener("click", async () => {
        window.DayPilotUI?.setButtonProgress(analyzeBtn, true, "Triaging...");
        try {
            const resp = await fetch("/api/emails/analyze", { method: "POST" });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || "AI triage failed.");
            allEmails = data.emails || [];
            renderEmails();
            if (selectedEmail) {
                const updated = allEmails.find((e) => e.gmail_id === selectedEmail.gmail_id);
                if (updated) selectEmail(updated);
            }
            window.DayPilotUI?.showToast(
                `Summarized inbox & queued ${data.proposed_tasks_count || 0} suggested tasks in Assistant`,
                "success"
            );
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        } finally {
            window.DayPilotUI?.setButtonProgress(analyzeBtn, false);
        }
    });

    emailToTaskBtn?.addEventListener("click", async () => {
        if (!selectedEmail) return;
        window.DayPilotUI?.setButtonProgress(emailToTaskBtn, true, "Creating...");
        try {
            const resp = await fetch("/api/tasks", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    title: `Follow up: ${selectedEmail.subject}`.slice(0, 155),
                    description: selectedEmail.ai_summary || selectedEmail.snippet,
                    priority: selectedEmail.is_important ? "high" : "medium",
                    deadline: selectedEmail.detected_deadline || "",
                    status: "todo",
                    source: "email",
                }),
            });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || "Failed to create task.");
            window.DayPilotUI?.showToast("Task created from email", "success");
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        } finally {
            window.DayPilotUI?.setButtonProgress(emailToTaskBtn, false);
        }
    });

    function openCompose(to = "", subject = "") {
        if (!composeModal) return;
        composeTo.value = to;
        composeSubject.value = subject;
        composeBody.value = "";
        composeModal.classList.add("visible");
        composeModal.setAttribute("aria-hidden", "false");
    }

    function closeCompose() {
        if (!composeModal) return;
        composeModal.classList.remove("visible");
        composeModal.setAttribute("aria-hidden", "true");
    }

    composeBtn?.addEventListener("click", () => openCompose());
    emailReplyBtn?.addEventListener("click", () => {
        if (!selectedEmail) return;
        const match = selectedEmail.sender.match(/<([^>]+)>/);
        const addr = match ? match[1] : selectedEmail.sender;
        const subj = selectedEmail.subject.startsWith("Re:")
            ? selectedEmail.subject
            : `Re: ${selectedEmail.subject}`;
        openCompose(addr, subj);
    });
    closeComposeBtn?.addEventListener("click", closeCompose);
    cancelComposeBtn?.addEventListener("click", closeCompose);

    if (holdSendBtn && window.DayPilotUI?.attachHoldToConfirm) {
        window.DayPilotUI.attachHoldToConfirm(holdSendBtn, {
            holdMs: 850,
            onConfirm: async () => {
                const to = composeTo.value.trim();
                const subject = composeSubject.value.trim();
                const body = composeBody.value.trim();
                if (!to || !subject || !body) {
                    window.DayPilotUI?.showToast("Please complete To, Subject, and Message.", "error");
                    return;
                }
                window.DayPilotUI?.setButtonProgress(holdSendBtn, true, "Sending...");
                try {
                    const resp = await fetch("/api/emails/send", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ to, subject, body, confirmed: true }),
                    });
                    const data = await resp.json();
                    if (!resp.ok) throw new Error(data.error || "Send failed.");
                    closeCompose();
                    window.DayPilotUI?.showToast(`Email sent to ${to}`, "success");
                } catch (err) {
                    window.DayPilotUI?.showToast(err.message, "error");
                } finally {
                    window.DayPilotUI?.setButtonProgress(holdSendBtn, false);
                }
            },
        });
    }

    loadEmails();
});
