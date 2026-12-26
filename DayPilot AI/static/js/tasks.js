/**
 * DayPilot — Task Manager Controller
 *
 * Full SQLite CRUD with Apple Reminders Checkmark Draw completion,
 * Drag Lift Kanban moves, Swipe Actions (right = complete, left = delete),
 * Origin-Aware task menus, Search Expand, Delete Collapse, and Hold-to-Confirm
 * bulk cleanup.
 */

document.addEventListener("DOMContentLoaded", () => {
    const createForm = document.getElementById("task-create-form");
    const newTitleInput = document.getElementById("new-task-title");
    const newPriorityInput = document.getElementById("new-task-priority");
    const newDeadlineInput = document.getElementById("new-task-deadline");
    const newStatusInput = document.getElementById("new-task-status");
    const newDescriptionInput = document.getElementById("new-task-description");
    const createSubmitBtn = document.getElementById("create-task-submit-btn");
    const toggleComposerBtn = document.getElementById("toggle-task-composer-btn");
    const clearCompletedBtn = document.getElementById("clear-completed-btn");

    const filterButtons = document.querySelectorAll(".filter-pill[data-priority]");
    const filterStatus = document.getElementById("priority-filter-status");
    const searchExpandEl = document.getElementById("tasks-search-expand");

    // Edit Modal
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
    let searchQuery = "";
    let draggedTaskId = null;

    function formatDeadline(deadlineStr) {
        if (!deadlineStr) return { text: "", overdue: false };
        const today = new Date();
        today.setHours(0, 0, 0, 0);
        const dueDate = new Date(`${deadlineStr}T00:00:00`);
        if (Number.isNaN(dueDate.getTime())) {
            return { text: deadlineStr, overdue: false };
        }
        const formatted = dueDate.toLocaleDateString(undefined, {
            month: "short",
            day: "numeric",
        });
        return {
            text: `Due ${formatted}`,
            overdue: dueDate < today,
        };
    }

    function createTaskCard(task) {
        const swipeWrap = document.createElement("div");
        swipeWrap.className = "swipe-container";
        swipeWrap.setAttribute("data-task-id", String(task.id));

        const swipeBackdrop = document.createElement("div");
        swipeBackdrop.className = "swipe-backdrop";

        const card = document.createElement("div");
        card.className = `task-card draggable-card swipe-foreground${task.status === "completed" ? " is-completed" : ""}`;
        card.setAttribute("draggable", "true");

        // Header row: Checkmark Draw button + Title + Origin Aware Menu
        const headerRow = document.createElement("div");
        headerRow.className = "task-card-header-row";

        const checkGroup = document.createElement("div");
        checkGroup.className = "task-card-check-group";

        const checkBtn = document.createElement("button");
        checkBtn.type = "button";
        checkBtn.className = `check-circle-btn${task.status === "completed" ? " is-checked" : ""}`;
        checkBtn.setAttribute("aria-label", task.status === "completed" ? `Reopen ${task.title}` : `Complete ${task.title}`);
        checkBtn.setAttribute("aria-pressed", String(task.status === "completed"));
        checkBtn.innerHTML = `
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">
                <polyline class="check-svg-path" points="20 6 9 17 4 12" />
            </svg>
        `;
        checkBtn.addEventListener("click", () => {
            const nextStatus = task.status === "completed" ? "todo" : "completed";
            window.DayPilotUI?.triggerCheckDraw(checkBtn, nextStatus === "completed");
            patchTask(task.id, { status: nextStatus });
        });

        const titleEl = document.createElement("h3");
        titleEl.className = "task-card-title";
        titleEl.textContent = task.title;

        checkGroup.appendChild(checkBtn);
        checkGroup.appendChild(titleEl);

        const menuBtn = document.createElement("button");
        menuBtn.type = "button";
        menuBtn.className = "btn btn-ghost btn-icon btn-sm";
        menuBtn.setAttribute("aria-label", `Task actions for ${task.title}`);
        menuBtn.textContent = "⋯";
        menuBtn.addEventListener("click", (e) => {
            e.stopPropagation();
            const menuItems = [
                { label: "Edit task", onSelect: () => openEditModal(task) },
            ];
            if (task.status !== "todo") {
                menuItems.push({ label: "Move to To-do", onSelect: () => patchTask(task.id, { status: "todo" }) });
            }
            if (task.status !== "in_progress") {
                menuItems.push({ label: "Move to In Progress", onSelect: () => patchTask(task.id, { status: "in_progress" }) });
            }
            if (task.status !== "completed") {
                menuItems.push({ label: "Mark Completed", onSelect: () => patchTask(task.id, { status: "completed" }) });
            }
            menuItems.push({
                label: "Delete task",
                danger: true,
                onSelect: () => removeTask(task.id, swipeWrap),
            });
            window.DayPilotUI?.openOriginMenu(menuBtn, menuItems);
        });

        headerRow.appendChild(checkGroup);
        headerRow.appendChild(menuBtn);
        card.appendChild(headerRow);

        if (task.description) {
            const descEl = document.createElement("p");
            descEl.className = "task-card-desc";
            descEl.textContent = task.description;
            card.appendChild(descEl);
        }

        // Footer: Priority badge + Due Date
        const footerRow = document.createElement("div");
        footerRow.className = "task-card-footer";

        const priorityTag = document.createElement("span");
        priorityTag.className = `priority-tag priority-${task.priority}`;
        priorityTag.textContent = task.priority.charAt(0).toUpperCase() + task.priority.slice(1);
        footerRow.appendChild(priorityTag);

        const deadlineInfo = formatDeadline(task.deadline);
        if (deadlineInfo.text) {
            const deadlineEl = document.createElement("span");
            deadlineEl.className = `task-deadline${deadlineInfo.overdue && task.status !== "completed" ? " overdue" : ""}`;
            deadlineEl.textContent = deadlineInfo.text;
            footerRow.appendChild(deadlineEl);
        }

        card.appendChild(footerRow);

        // Drag Lift events
        card.addEventListener("dragstart", (e) => {
            draggedTaskId = task.id;
            card.classList.add("is-dragging");
            e.dataTransfer?.setData("text/plain", String(task.id));
        });
        card.addEventListener("dragend", () => {
            draggedTaskId = null;
            card.classList.remove("is-dragging");
            document.querySelectorAll(".drop-zone-active").forEach((z) => z.classList.remove("drop-zone-active"));
        });

        // Swipe Actions (right = toggle complete, left = delete)
        window.DayPilotUI?.attachSwipeAction(swipeWrap, card, swipeBackdrop, {
            onSwipeRight: () => {
                const nextStatus = task.status === "completed" ? "todo" : "completed";
                patchTask(task.id, { status: nextStatus });
            },
            onSwipeLeft: () => removeTask(task.id, swipeWrap),
        });

        swipeWrap.appendChild(swipeBackdrop);
        swipeWrap.appendChild(card);
        return swipeWrap;
    }

    function renderTasks(animate = false) {
        const q = searchQuery.trim().toLowerCase();
        const filtered = allTasks.filter((t) => {
            const matchesPriority = activePriority === "all" || t.priority === activePriority;
            const matchesSearch =
                !q ||
                t.title.toLowerCase().includes(q) ||
                (t.description || "").toLowerCase().includes(q);
            return matchesPriority && matchesSearch;
        });

        STATUSES.forEach((status) => {
            const listEl = document.getElementById(`list-${status}`);
            const emptyEl = document.getElementById(`empty-${status}`);
            const countEl = document.getElementById(`count-${status}`);
            if (!listEl || !emptyEl || !countEl) return;

            const items = filtered.filter((t) => t.status === status);
            countEl.textContent = String(items.length);

            const drawList = () => {
                listEl.innerHTML = "";
                if (items.length === 0) {
                    emptyEl.hidden = false;
                } else {
                    emptyEl.hidden = true;
                    items.forEach((task) => listEl.appendChild(createTaskCard(task)));
                }
            };

            if (animate && window.DayPilotUI?.skeletonHandoff) {
                window.DayPilotUI.skeletonHandoff(listEl, drawList);
            } else {
                drawList();
            }
        });

        const completedCount = allTasks.filter((t) => t.status === "completed").length;
        if (clearCompletedBtn) {
            clearCompletedBtn.disabled = completedCount === 0;
        }
        filterStatus.textContent = `${filtered.length} ${filtered.length === 1 ? "task" : "tasks"}`;
    }

    // Drag-and-drop columns
    document.querySelectorAll(".kanban-column[data-status-column]").forEach((col) => {
        const targetStatus = col.getAttribute("data-status-column");
        col.addEventListener("dragover", (e) => {
            if (draggedTaskId !== null) {
                e.preventDefault();
                col.classList.add("drop-zone-active");
            }
        });
        col.addEventListener("dragleave", (e) => {
            if (!col.contains(e.relatedTarget)) {
                col.classList.remove("drop-zone-active");
            }
        });
        col.addEventListener("drop", async (e) => {
            e.preventDefault();
            col.classList.remove("drop-zone-active");
            const taskId = draggedTaskId || Number(e.dataTransfer?.getData("text/plain"));
            if (!taskId || !targetStatus) return;
            const current = allTasks.find((t) => t.id === taskId);
            if (!current || current.status === targetStatus) return;
            await patchTask(taskId, { status: targetStatus });
        });
    });

    async function loadTasks() {
        try {
            const response = await fetch("/api/tasks");
            if (!response.ok) throw new Error("Failed to load tasks.");
            const data = await response.json();
            allTasks = Array.isArray(data.tasks) ? data.tasks : [];
            renderTasks(true);
        } catch (err) {
            filterStatus.textContent = "Could not load tasks.";
            window.DayPilotUI?.showToast(err.message, "error");
        }
    }

    async function createTask(payload) {
        window.DayPilotUI?.setButtonProgress(createSubmitBtn, true, "Saving...");
        try {
            const response = await fetch("/api/tasks", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || "Could not create task.");

            allTasks.unshift(data.task);
            renderTasks(false);
            createForm.reset();
            newPriorityInput.value = "medium";
            newStatusInput.value = "todo";
            window.DayPilotUI?.showToast("Task saved", "success");
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        } finally {
            window.DayPilotUI?.setButtonProgress(createSubmitBtn, false);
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
            if (!response.ok) throw new Error(data.error || "Could not update task.");
            allTasks = allTasks.map((t) => (t.id === taskId ? data.task : t));
            renderTasks(false);
            return true;
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
            return false;
        }
    }

    async function removeTask(taskId, rowEl) {
        try {
            const response = await fetch(`/api/tasks/${taskId}`, { method: "DELETE" });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || "Could not delete task.");

            const finalize = () => {
                allTasks = allTasks.filter((t) => t.id !== taskId);
                renderTasks(false);
            };
            if (rowEl && window.DayPilotUI?.deleteCollapse) {
                window.DayPilotUI.deleteCollapse(rowEl, finalize);
            } else {
                finalize();
            }
            window.DayPilotUI?.showToast("Task deleted", "info");
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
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

        const saveBtn = document.getElementById("save-edit-task-btn");
        window.DayPilotUI?.setButtonProgress(saveBtn, true, "Saving...");
        const saved = await patchTask(taskId, {
            title,
            description: editDescriptionInput.value.trim(),
            priority: editPriorityInput.value,
            status: editStatusInput.value,
            deadline: editDeadlineInput.value,
        });
        window.DayPilotUI?.setButtonProgress(saveBtn, false);
        if (saved) {
            closeEditModal();
            window.DayPilotUI?.showToast("Task updated", "success");
        }
    });

    toggleComposerBtn?.addEventListener("click", () => {
        newTitleInput?.focus();
        newTitleInput?.scrollIntoView({ behavior: "smooth", block: "center" });
    });

    if (clearCompletedBtn && window.DayPilotUI?.attachHoldToConfirm) {
        window.DayPilotUI.attachHoldToConfirm(clearCompletedBtn, {
            holdMs: 750,
            onConfirm: async () => {
                try {
                    const resp = await fetch("/api/tasks/clear-completed", { method: "POST" });
                    const data = await resp.json();
                    if (!resp.ok) throw new Error(data.error || "Failed to clear completed.");
                    allTasks = allTasks.filter((t) => t.status !== "completed");
                    renderTasks(false);
                    window.DayPilotUI?.showToast(`Cleared ${data.removed} completed tasks`, "info");
                } catch (err) {
                    window.DayPilotUI?.showToast(err.message, "error");
                }
            },
        });
    }

    if (searchExpandEl && window.DayPilotUI?.initSearchExpand) {
        window.DayPilotUI.initSearchExpand(searchExpandEl, (val) => {
            searchQuery = val;
            renderTasks(false);
        });
    }

    closeEditModalBtn?.addEventListener("click", closeEditModal);
    cancelEditModalBtn?.addEventListener("click", closeEditModal);
    editModal?.addEventListener("click", (e) => {
        if (e.target === editModal) closeEditModal();
    });
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && editModal?.classList.contains("visible")) {
            closeEditModal();
        }
    });

    filterButtons.forEach((button) => {
        button.addEventListener("click", () => {
            activePriority = button.getAttribute("data-priority") || "all";
            filterButtons.forEach((btn) => btn.classList.remove("active"));
            button.classList.add("active");
            renderTasks(false);
        });
    });

    loadTasks();
});
