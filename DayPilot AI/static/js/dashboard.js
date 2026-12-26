/**
 * DayPilot — Dashboard Controller
 *
 * Handles time-aware greeting, Carousel Depth workflows, inline quick task
 * creation, and Checkmark Draw task completion directly from Today view.
 */

document.addEventListener("DOMContentLoaded", () => {
    const greetingEl = document.getElementById("dashboard-greeting");
    if (greetingEl) {
        const hour = new Date().getHours();
        const part = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
        greetingEl.textContent = `${part}. Ready for today?`;
    }

    const carouselEl = document.getElementById("dash-ai-carousel");
    if (carouselEl && window.DayPilotUI?.initDepthCarousel) {
        window.DayPilotUI.initDepthCarousel(carouselEl);
    }

    const quickForm = document.getElementById("dash-quick-task-form");
    const quickInput = document.getElementById("dash-quick-task-input");
    const taskList = document.getElementById("dash-task-list");
    const emptyBox = document.getElementById("dash-tasks-empty");

    function updateMetricsFromStats(stats) {
        if (!stats) return;
        const pendingEl = document.getElementById("dash-kpi-pending");
        const completedTextEl = document.getElementById("dash-kpi-completed-text");
        const rateEl = document.getElementById("dash-kpi-rate");
        const ringEl = document.getElementById("dash-progress-ring");
        const ringVal = document.getElementById("dash-ring-value");
        const barFill = document.getElementById("dash-bar-tasks");
        const barLabel = document.getElementById("dash-bar-tasks-label");
        const pulseBadge = document.getElementById("dash-pulse-badge");

        if (pendingEl && window.DayPilotUI) {
            window.DayPilotUI.animateOdometer(pendingEl, stats.pending);
        }
        if (rateEl && window.DayPilotUI) {
            window.DayPilotUI.animateOdometer(rateEl, stats.completion_rate, "%");
        }
        if (completedTextEl) completedTextEl.textContent = String(stats.completed);
        if (ringEl) {
            ringEl.style.background = `conic-gradient(var(--accent) ${stats.completion_rate * 3.6}deg, var(--bg-input) 0deg)`;
        }
        if (ringVal) ringVal.textContent = `${stats.completion_rate}%`;
        if (barFill) barFill.style.width = `${stats.completion_rate}%`;
        if (barLabel) barLabel.textContent = `${stats.completed} / ${stats.total}`;
        if (pulseBadge) pulseBadge.textContent = `${stats.completed} of ${stats.total} tasks done`;
    }

    function bindCheckButton(btn) {
        btn.addEventListener("click", async () => {
            const taskId = Number(btn.getAttribute("data-task-id"));
            const row = btn.closest(".dash-task-row");
            if (!taskId || !row) return;

            const isChecked = btn.classList.contains("is-checked");
            const nextStatus = isChecked ? "todo" : "completed";
            window.DayPilotUI?.triggerCheckDraw(btn, !isChecked);
            row.classList.toggle("is-done", !isChecked);

            try {
                const resp = await fetch(`/api/tasks/${taskId}`, {
                    method: "PATCH",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ status: nextStatus }),
                });
                const data = await resp.json();
                if (!resp.ok) throw new Error(data.error || "Failed to update task.");
                updateMetricsFromStats(data.stats);
                window.DayPilotUI?.showToast(
                    nextStatus === "completed" ? "Task completed" : "Task reopened",
                    "success"
                );
            } catch (err) {
                window.DayPilotUI?.triggerCheckDraw(btn, isChecked);
                row.classList.toggle("is-done", isChecked);
                window.DayPilotUI?.showToast(err.message, "error");
            }
        });
    }

    document.querySelectorAll(".dash-check-btn").forEach(bindCheckButton);

    quickForm?.addEventListener("submit", async (event) => {
        event.preventDefault();
        const title = quickInput?.value.trim();
        if (!title) return;

        const submitBtn = quickForm.querySelector("button[type='submit']");
        window.DayPilotUI?.setButtonProgress(submitBtn, true, "Adding...");

        try {
            const resp = await fetch("/api/tasks", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ title, priority: "medium", status: "todo" }),
            });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || "Could not create task.");

            const task = data.task;
            const row = document.createElement("div");
            row.className = "dash-task-row";
            row.setAttribute("data-task-id", String(task.id));
            row.innerHTML = `
                <div class="dash-task-left">
                    <button type="button" class="check-circle-btn dash-check-btn" data-task-id="${task.id}" aria-pressed="false">
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">
                            <polyline class="check-svg-path" points="20 6 9 17 4 12" />
                        </svg>
                    </button>
                    <span class="dash-task-title"></span>
                </div>
                <span class="priority-tag priority-${task.priority}">${task.priority.charAt(0).toUpperCase() + task.priority.slice(1)}</span>
            `;
            row.querySelector(".dash-task-title").textContent = task.title;
            const checkBtn = row.querySelector(".dash-check-btn");
            checkBtn.setAttribute("aria-label", `Complete ${task.title}`);
            bindCheckButton(checkBtn);

            taskList?.prepend(row);
            if (emptyBox) emptyBox.hidden = true;
            quickInput.value = "";
            updateMetricsFromStats(data.stats);
            window.DayPilotUI?.showToast("Task added", "success");
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        } finally {
            window.DayPilotUI?.setButtonProgress(submitBtn, false);
        }
    });
});
