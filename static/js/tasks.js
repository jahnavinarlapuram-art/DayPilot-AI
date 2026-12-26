/**
 * DayPilot AI - Task Manager Script (SQLite-backed)
 *
 * Manages local tasks via Flask's /api/tasks endpoints:
 * load, create, edit, complete/reopen, stage move, priority filter, and delete.
 */

document.addEventListener("DOMContentLoaded", () => {
    const createForm = document.getElementById("task-create-form");
    const newTitleInput = document.getElementById("new-task-title");
    const newPriorityInput = document.getElementById("new-task-priority");
    const newDeadlineInput = document.getElementById("new-task-deadline");
    const newStatusInput = document.getElementById("new-task-status");
    const newDescriptionInput = document.getElementById("new-task-description");
    const feedbackEl = document.getElementById("task-form-feedback");
    const focusNewTaskBtn = document.getElementById("focus-new-task-btn");

    const filterButtons = document.querySelectorAll(".filter-pill[data-priority]");
    const filterStatus = document.getElementById("priority-filter-status");

    // Edit Modal Elements
    const editModal = document.getElementById("edit-task-modal");
    const editForm = document.getElementById("task-edit-form");
    const editIdInput = document.getElementById("edit-task-id");
    const editTitleInput = document.getElementById("edit-task-title");
    const editDescriptionInput = document.getElementById("edit-task-description");
    const editPriorityInput = document.getElementById("edit-task-priority");
    const editStatusInput = document.getElementById("edit-task-status");
    const editDeadlineInput = document.getElementById("edit-task-deadline");
    const closeEditModalBtn = document.getElementById("close-edit-modal-btn");
    const cancelEditModalBtn = document.getElementById("cancel-edit-modal-btn");

    if (!createForm || !filterStatus) return;

    const STATUSES = ["todo", "in_progress", "completed"];
    let allTasks = [];
    let activePriority = "all";

    function showFeedback(message, isError = false) {
        if (!feedbackEl) return;
        feedbackEl.textContent = message;
        feedbackEl.classList.toggle("error", isError);
        if (message) {
            setTimeout(() => {
                if (feedbackEl.textContent === message) {
                    feedbackEl.textContent = "";
                    feedbackEl.classList.remove("error");
                }
            }, 3500);
        }
    }

    function formatDeadline(deadlineStr) {
        if (!deadlineStr) return { text: "No due date", overdue: false };
        const today = new Date();
        today.setHours(0, 0, 0, 0);
        const dueDate = new Date(`${deadlineStr}T00:00:00`);
        if (Number.isNaN(dueDate.getTime())) {
            return { text: deadlineStr, overdue: false };
        }
        const formatted = dueDate.toLocaleDateString(undefined, {
            month: "short",
            day: "numeric",
            year: "numeric",
        });
        return {
            text: `Due ${formatted}`,
            overdue: dueDate < today,
        };
    }

    function createTaskCard(task) {
        const card = document.createElement("div");
        card.className = "task-card";
        if (task.status === "completed") {
            card.classList.add("is-completed");
        }

        // Top row: priority + due date
        const metaRow = document.createElement("div");
        metaRow.className = "task-card-meta";

        const priorityTag = document.createElement("span");
        priorityTag.className = `priority-tag priority-${task.priority}`;
        priorityTag.textContent =
            task.priority.charAt(0).toUpperCase() + task.priority.slice(1);

        const deadlineInfo = formatDeadline(task.deadline);
        const deadlineEl = document.createElement("span");
        deadlineEl.className = "task-deadline";
        if (deadlineInfo.overdue && task.status !== "completed") {
            deadlineEl.classList.add("overdue");
        }
        deadlineEl.textContent = deadlineInfo.text;

        metaRow.appendChild(priorityTag);
        metaRow.appendChild(deadlineEl);

        // Title & description
        const titleEl = document.createElement("h3");
        titleEl.className = "task-card-title";
        titleEl.textContent = task.title;

        card.appendChild(metaRow);
        card.appendChild(titleEl);

        if (task.description) {
            const descEl = document.createElement("p");
            descEl.className = "task-card-desc";
            descEl.textContent = task.description;
            card.appendChild(descEl);
        }

        // Actions row
        const actionsRow = document.createElement("div");
        actionsRow.className = "task-card-actions";

        const toggleBtn = document.createElement("button");
        toggleBtn.type = "button";
        toggleBtn.className = task.status === "completed" ? "btn btn-secondary btn-sm" : "btn btn-approve btn-sm";
        toggleBtn.textContent = task.status === "completed" ? "Reopen" : "Complete";
        toggleBtn.addEventListener("click", () => {
            const nextStatus = task.status === "completed" ? "todo" : "completed";
            patchTask(task.id, { status: nextStatus });
        });

        const stageSelect = document.createElement("select");
        stageSelect.className = "task-stage-select";
        stageSelect.setAttribute("aria-label", `Change stage for ${task.title}`);
        [
            { value: "todo", label: "To-do" },
            { value: "in_progress", label: "In Progress" },
            { value: "completed", label: "Completed" },
        ].forEach((opt) => {
            const option = document.createElement("option");
            option.value = opt.value;
            option.textContent = opt.label;
            if (opt.value === task.status) option.selected = true;
            stageSelect.appendChild(option);
        });
        stageSelect.addEventListener("change", () => {
            patchTask(task.id, { status: stageSelect.value });
        });

        const editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className = "btn btn-ghost btn-sm";
        editBtn.textContent = "Edit";
        editBtn.addEventListener("click", () => openEditModal(task));

        const deleteBtn = document.createElement("button");
        deleteBtn.type = "button";
        deleteBtn.className = "btn btn-reject btn-sm";
        deleteBtn.textContent = "Delete";
        deleteBtn.addEventListener("click", () => removeTask(task.id));

        actionsRow.appendChild(toggleBtn);
        actionsRow.appendChild(stageSelect);
        actionsRow.appendChild(editBtn);
        actionsRow.appendChild(deleteBtn);
        card.appendChild(actionsRow);

        return card;
    }

    function renderTasks() {
        const filtered =
            activePriority === "all"
                ? allTasks
                : allTasks.filter((t) => t.priority === activePriority);

        STATUSES.forEach((status) => {
            const listEl = document.getElementById(`list-${status}`);
            const emptyEl = document.getElementById(`empty-${status}`);
            const countEl = document.getElementById(`count-${status}`);
            if (!listEl || !emptyEl || !countEl) return;

            const items = filtered.filter((t) => t.status === status);
            listEl.innerHTML = "";
            countEl.textContent = String(items.length);

            if (items.length === 0) {
                emptyEl.hidden = false;
            } else {
                emptyEl.hidden = true;
                items.forEach((task) => {
                    listEl.appendChild(createTaskCard(task));
                });
            }
        });

        const priorityText =
            activePriority === "all"
                ? "all priority levels"
                : `${activePriority} priority`;
        filterStatus.textContent = `Showing ${priorityText} • ${filtered.length} ${filtered.length === 1 ? "task" : "tasks"}`;
    }

    async function loadTasks() {
        try {
            const response = await fetch("/api/tasks");
            if (!response.ok) throw new Error("Failed to load tasks.");
            const data = await response.json();
            allTasks = Array.isArray(data.tasks) ? data.tasks : [];
            renderTasks();
        } catch (err) {
            filterStatus.textContent = "Could not load tasks from local database.";
            showFeedback(err.message, true);
        }
    }

    async function createTask(payload) {
        try {
            const response = await fetch("/api/tasks", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || "Could not create task.");
            }
            allTasks.unshift(data.task);
            renderTasks();
            createForm.reset();
            newPriorityInput.value = "medium";
            newStatusInput.value = "todo";
            showFeedback("Task saved to SQLite.");
        } catch (err) {
            showFeedback(err.message, true);
        }
    }

    async function patchTask(taskId, updates) {
        try {
            const response = await fetch(`/api/tasks/${taskId}`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(updates),
            });
            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || "Could not update task.");
            }
            allTasks = allTasks.map((t) => (t.id === taskId ? data.task : t));
            renderTasks();
            return true;
        } catch (err) {
            showFeedback(err.message, true);
            return false;
        }
    }

    async function removeTask(taskId) {
        try {
            const response = await fetch(`/api/tasks/${taskId}`, {
                method: "DELETE",
            });
            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || "Could not delete task.");
            }
            allTasks = allTasks.filter((t) => t.id !== taskId);
            renderTasks();
            showFeedback("Task deleted.");
        } catch (err) {
            showFeedback(err.message, true);
        }
    }

    function openEditModal(task) {
        if (!editModal) return;
        editIdInput.value = String(task.id);
        editTitleInput.value = task.title;
        editDescriptionInput.value = task.description || "";
        editPriorityInput.value = task.priority;
        editStatusInput.value = task.status;
        editDeadlineInput.value = task.deadline || "";

        editModal.classList.add("visible");
        editModal.setAttribute("aria-hidden", "false");
        document.body.style.overflow = "hidden";
        editTitleInput.focus();
    }

    function closeEditModal() {
        if (!editModal) return;
        editModal.classList.remove("visible");
        editModal.setAttribute("aria-hidden", "true");
        document.body.style.overflow = "";
    }

    createForm.addEventListener("submit", (event) => {
        event.preventDefault();
        const title = newTitleInput.value.trim();
        if (!title) {
            showFeedback("Please enter a task title.", true);
            newTitleInput.focus();
            return;
        }
        createTask({
            title,
            description: newDescriptionInput.value.trim(),
            priority: newPriorityInput.value,
            deadline: newDeadlineInput.value,
            status: newStatusInput.value,
        });
    });

    editForm?.addEventListener("submit", async (event) => {
        event.preventDefault();
        const taskId = Number(editIdInput.value);
        const title = editTitleInput.value.trim();
        if (!taskId || !title) return;

        const saved = await patchTask(taskId, {
            title,
            description: editDescriptionInput.value.trim(),
            priority: editPriorityInput.value,
            status: editStatusInput.value,
            deadline: editDeadlineInput.value,
        });
        if (saved) {
            closeEditModal();
            showFeedback("Task updated.");
        }
    });

    focusNewTaskBtn?.addEventListener("click", () => {
        newTitleInput?.focus();
        newTitleInput?.scrollIntoView({ behavior: "smooth", block: "center" });
    });

    closeEditModalBtn?.addEventListener("click", closeEditModal);
    cancelEditModalBtn?.addEventListener("click", closeEditModal);
    editModal?.addEventListener("click", (event) => {
        if (event.target === editModal) closeEditModal();
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && editModal?.classList.contains("visible")) {
            closeEditModal();
        }
    });

    filterButtons.forEach((button) => {
        button.addEventListener("click", () => {
            activePriority = button.getAttribute("data-priority") || "all";
            filterButtons.forEach((btn) => btn.classList.remove("active"));
            button.classList.add("active");
            renderTasks();
        });
    });

    loadTasks();
});
