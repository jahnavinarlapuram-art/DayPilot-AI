/**
 * DayPilot — Calendar Controller
 *
 * Renders Daily, Weekly, and Monthly calendar views backed by SQLite & Google
 * Calendar API, supports clicking slots to create events, Drag Lift rescheduling,
 * Origin-Aware event menus, and Free Time slot discovery.
 */

document.addEventListener("DOMContentLoaded", () => {
    const periodTitle = document.getElementById("calendar-period-title");
    const daySlotsEl = document.getElementById("day-time-slots");
    const weekGridEl = document.getElementById("week-grid");
    const monthGridEl = document.getElementById("month-days-grid");
    const freeStripEl = document.getElementById("free-slots-strip");

    const prevBtn = document.getElementById("cal-prev-btn");
    const todayBtn = document.getElementById("cal-today-btn");
    const nextBtn = document.getElementById("cal-next-btn");
    const syncBtn = document.getElementById("cal-sync-btn");
    const freeTimeBtn = document.getElementById("cal-free-time-btn");
    const newEventBtn = document.getElementById("cal-new-event-btn");
    const viewBtns = document.querySelectorAll(".segment-btn[data-view]");

    // Modal Elements
    const modal = document.getElementById("event-modal");
    const modalTitle = document.getElementById("event-modal-title");
    const form = document.getElementById("event-form");
    const idInput = document.getElementById("event-id");
    const titleInput = document.getElementById("event-title");
    const dateInput = document.getElementById("event-date");
    const startInput = document.getElementById("event-start");
    const endInput = document.getElementById("event-end");
    const locInput = document.getElementById("event-location");
    const descInput = document.getElementById("event-description");
    const syncGoogleCheckbox = document.getElementById("event-sync-google");
    const closeModalBtn = document.getElementById("close-event-modal-btn");
    const cancelModalBtn = document.getElementById("cancel-event-modal-btn");

    if (!periodTitle || !daySlotsEl || !weekGridEl || !monthGridEl) return;

    let currentView = "day";
    let selectedDate = new Date();
    let allEvents = [];
    let draggedEventId = null;

    const START_HOUR = 7;
    const END_HOUR = 21;

    function toIsoDate(dateObj) {
        const y = dateObj.getFullYear();
        const m = String(dateObj.getMonth() + 1).padStart(2, "0");
        const d = String(dateObj.getDate()).padStart(2, "0");
        return `${y}-${m}-${d}`;
    }

    function formatHour(hour) {
        const suffix = hour >= 12 ? "PM" : "AM";
        const normalized = hour % 12 === 0 ? 12 : hour % 12;
        return `${normalized}:00 ${suffix}`;
    }

    function isSameDay(a, b) {
        return (
            a.getFullYear() === b.getFullYear() &&
            a.getMonth() === b.getMonth() &&
            a.getDate() === b.getDate()
        );
    }

    function getStartOfWeek(date) {
        const copy = new Date(date);
        copy.setDate(copy.getDate() - copy.getDay());
        copy.setHours(0, 0, 0, 0);
        return copy;
    }

    function openEventModal({ event = null, defaultDate = null, defaultHour = 9 } = {}) {
        if (!modal) return;
        if (event) {
            modalTitle.textContent = "Edit Event";
            idInput.value = String(event.id);
            titleInput.value = event.title;
            dateInput.value = event.date;
            startInput.value = event.start_time;
            endInput.value = event.end_time;
            locInput.value = event.location || "";
            descInput.value = event.description || "";
        } else {
            modalTitle.textContent = "New Event";
            idInput.value = "";
            titleInput.value = "";
            dateInput.value = defaultDate || toIsoDate(selectedDate);
            startInput.value = `${String(defaultHour).padStart(2, "0")}:00`;
            endInput.value = `${String(Math.min(23, defaultHour + 1)).padStart(2, "0")}:00`;
            locInput.value = "";
            descInput.value = "";
        }
        modal.classList.add("visible");
        modal.setAttribute("aria-hidden", "false");
        titleInput.focus();
    }

    function closeEventModal() {
        if (!modal) return;
        modal.classList.remove("visible");
        modal.setAttribute("aria-hidden", "true");
    }

    function eventStartHour(ev) {
        const parts = (ev.start_time || "09:00").split(":");
        return Math.max(START_HOUR, Math.min(END_HOUR, Number(parts[0]) || 9));
    }

    function createEventPill(ev) {
        const pill = document.createElement("div");
        pill.className = `cal-event-pill draggable-card${ev.source === "google" ? " source-google" : ""}`;
        pill.setAttribute("draggable", "true");
        pill.dataset.eventId = String(ev.id);

        const info = document.createElement("div");
        const title = document.createElement("div");
        title.style.fontWeight = "600";
        title.textContent = ev.title;

        const meta = document.createElement("div");
        meta.className = "cal-event-meta";
        meta.textContent = `${ev.start_time}–${ev.end_time}${ev.location ? ` • ${ev.location}` : ""}`;

        info.appendChild(title);
        info.appendChild(meta);

        const menuBtn = document.createElement("button");
        menuBtn.type = "button";
        menuBtn.className = "btn btn-ghost btn-icon btn-sm";
        menuBtn.setAttribute("aria-label", `Actions for ${ev.title}`);
        menuBtn.textContent = "⋯";
        menuBtn.addEventListener("click", (e) => {
            e.stopPropagation();
            window.DayPilotUI?.openOriginMenu(menuBtn, [
                {
                    label: "Edit event",
                    onSelect: () => openEventModal({ event: ev }),
                },
                {
                    label: "Delete event",
                    danger: true,
                    onSelect: () => deleteEvent(ev.id, pill),
                },
            ]);
        });

        pill.appendChild(info);
        pill.appendChild(menuBtn);

        pill.addEventListener("dragstart", (e) => {
            draggedEventId = ev.id;
            pill.classList.add("is-dragging");
            e.dataTransfer?.setData("text/plain", String(ev.id));
        });
        pill.addEventListener("dragend", () => {
            draggedEventId = null;
            pill.classList.remove("is-dragging");
            document.querySelectorAll(".drop-zone-active").forEach((z) => z.classList.remove("drop-zone-active"));
        });

        return pill;
    }

    function renderDayView() {
        daySlotsEl.innerHTML = "";
        const dateIso = toIsoDate(selectedDate);
        const dayEvents = allEvents.filter((e) => e.date === dateIso);
        const isToday = isSameDay(selectedDate, new Date());
        const currentHour = new Date().getHours();

        for (let hour = START_HOUR; hour <= END_HOUR; hour++) {
            const row = document.createElement("div");
            row.className = `time-slot-row${isToday && hour === currentHour ? " is-current-hour" : ""}`;

            const label = document.createElement("div");
            label.className = "time-slot-label";
            label.textContent = formatHour(hour);

            const content = document.createElement("div");
            content.className = "time-slot-content";

            const hourEvents = dayEvents.filter((ev) => eventStartHour(ev) === hour);
            if (hourEvents.length === 0) {
                const hint = document.createElement("div");
                hint.className = "slot-free-hint";
                hint.innerHTML = `<span>Open</span><span class="slot-add-ghost">+ Add event</span>`;
                content.appendChild(hint);
                content.style.cursor = "pointer";
                content.addEventListener("click", () => {
                    openEventModal({ defaultDate: dateIso, defaultHour: hour });
                });
            } else {
                hourEvents.forEach((ev) => content.appendChild(createEventPill(ev)));
            }

            // Drag-drop target to reschedule hour
            content.addEventListener("dragover", (e) => {
                if (draggedEventId !== null) {
                    e.preventDefault();
                    content.classList.add("drop-zone-active");
                }
            });
            content.addEventListener("dragleave", () => content.classList.remove("drop-zone-active"));
            content.addEventListener("drop", async (e) => {
                e.preventDefault();
                content.classList.remove("drop-zone-active");
                const evId = draggedEventId || Number(e.dataTransfer?.getData("text/plain"));
                if (!evId) return;
                const ev = allEvents.find((x) => x.id === evId);
                if (!ev) return;

                const [sh, sm] = ev.start_time.split(":").map(Number);
                const [eh, em] = ev.end_time.split(":").map(Number);
                const duration = Math.max(30, eh * 60 + em - (sh * 60 + sm));
                const newStartM = hour * 60;
                const newEndM = Math.min(23 * 60 + 59, newStartM + duration);
                const newStart = `${String(Math.floor(newStartM / 60)).padStart(2, "0")}:${String(newStartM % 60).padStart(2, "0")}`;
                const newEnd = `${String(Math.floor(newEndM / 60)).padStart(2, "0")}:${String(newEndM % 60).padStart(2, "0")}`;

                await patchEvent(evId, { date: dateIso, start_time: newStart, end_time: newEnd });
            });

            row.appendChild(label);
            row.appendChild(content);
            daySlotsEl.appendChild(row);
        }
    }

    function renderWeekView() {
        weekGridEl.innerHTML = "";
        const today = new Date();
        const weekStart = getStartOfWeek(selectedDate);

        const headerRow = document.createElement("div");
        headerRow.className = "week-header-row";
        const corner = document.createElement("div");
        corner.className = "week-time-cell";
        corner.textContent = "Time";
        headerRow.appendChild(corner);

        const weekDates = [];
        for (let i = 0; i < 7; i++) {
            const d = new Date(weekStart);
            d.setDate(weekStart.getDate() + i);
            weekDates.push(d);

            const head = document.createElement("div");
            head.className = `week-day-head${isSameDay(d, today) ? " today" : ""}`;
            head.textContent = d.toLocaleDateString(undefined, {
                weekday: "short",
                month: "numeric",
                day: "numeric",
            });
            headerRow.appendChild(head);
        }
        weekGridEl.appendChild(headerRow);

        for (let hour = START_HOUR; hour <= END_HOUR; hour += 2) {
            const bodyRow = document.createElement("div");
            bodyRow.className = "week-body-row";

            const timeCell = document.createElement("div");
            timeCell.className = "week-time-cell";
            timeCell.textContent = formatHour(hour);
            bodyRow.appendChild(timeCell);

            weekDates.forEach((d) => {
                const iso = toIsoDate(d);
                const slot = document.createElement("div");
                slot.className = "week-slot-cell";

                const matches = allEvents.filter(
                    (ev) => ev.date === iso && eventStartHour(ev) >= hour && eventStartHour(ev) < hour + 2
                );
                matches.forEach((ev) => {
                    const mini = document.createElement("button");
                    mini.type = "button";
                    mini.className = "week-mini-event";
                    mini.textContent = `${ev.start_time} ${ev.title}`;
                    mini.addEventListener("click", () => openEventModal({ event: ev }));
                    slot.appendChild(mini);
                });

                if (matches.length === 0) {
                    slot.style.cursor = "pointer";
                    slot.addEventListener("click", () => {
                        openEventModal({ defaultDate: iso, defaultHour: hour });
                    });
                }
                bodyRow.appendChild(slot);
            });

            weekGridEl.appendChild(bodyRow);
        }
    }

    function renderMonthView() {
        monthGridEl.innerHTML = "";
        const today = new Date();
        const year = selectedDate.getFullYear();
        const month = selectedDate.getMonth();
        const startOffset = new Date(year, month, 1).getDay();
        const gridStart = new Date(year, month, 1 - startOffset);

        for (let i = 0; i < 42; i++) {
            const cellDate = new Date(gridStart);
            cellDate.setDate(gridStart.getDate() + i);
            const iso = toIsoDate(cellDate);

            const cell = document.createElement("button");
            cell.type = "button";
            cell.className = "month-day-cell";
            if (cellDate.getMonth() !== month) cell.classList.add("other-month");
            if (isSameDay(cellDate, today)) cell.classList.add("today");
            if (isSameDay(cellDate, selectedDate)) cell.classList.add("selected");

            const num = document.createElement("span");
            num.className = "month-day-number";
            num.textContent = String(cellDate.getDate());
            cell.appendChild(num);

            const dayEvents = allEvents.filter((ev) => ev.date === iso);
            dayEvents.slice(0, 2).forEach((ev) => {
                const dot = document.createElement("span");
                dot.className = "month-event-dot-row";
                dot.textContent = `${ev.start_time} ${ev.title}`;
                cell.appendChild(dot);
            });
            if (dayEvents.length > 2) {
                const more = document.createElement("span");
                more.className = "text-xs text-muted";
                more.textContent = `+${dayEvents.length - 2} more`;
                cell.appendChild(more);
            }

            cell.addEventListener("click", () => {
                selectedDate = new Date(cellDate);
                setActiveView("day");
            });
            monthGridEl.appendChild(cell);
        }
    }

    function updatePeriodTitle() {
        if (currentView === "day") {
            periodTitle.textContent = selectedDate.toLocaleDateString(undefined, {
                weekday: "long",
                month: "long",
                day: "numeric",
                year: "numeric",
            });
        } else if (currentView === "week") {
            const start = getStartOfWeek(selectedDate);
            const end = new Date(start);
            end.setDate(start.getDate() + 6);
            periodTitle.textContent = `${start.toLocaleDateString(undefined, { month: "short", day: "numeric" })} – ${end.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}`;
        } else {
            periodTitle.textContent = selectedDate.toLocaleDateString(undefined, {
                month: "long",
                year: "numeric",
            });
        }
    }

    function setActiveView(viewName) {
        currentView = viewName;
        viewBtns.forEach((b) => {
            const isMatch = b.getAttribute("data-view") === viewName;
            b.classList.toggle("active", isMatch);
            b.setAttribute("aria-selected", String(isMatch));
        });
        renderCalendar();
    }

    function renderCalendar() {
        updatePeriodTitle();
        renderDayView();
        renderWeekView();
        renderMonthView();

        document.querySelectorAll(".calendar-view-container").forEach((el) => el.classList.remove("active"));
        document.getElementById(`view-${currentView}`)?.classList.add("active");
    }

    async function loadEvents() {
        try {
            const resp = await fetch("/api/calendar/events");
            const data = await resp.json();
            allEvents = Array.isArray(data.events) ? data.events : [];
            renderCalendar();
        } catch {
            window.DayPilotUI?.showToast("Could not load calendar events.", "error");
        }
    }

    async function patchEvent(eventId, updates) {
        try {
            const resp = await fetch(`/api/calendar/events/${eventId}`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(updates),
            });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || "Could not update event.");
            allEvents = allEvents.map((e) => (e.id === eventId ? data.event : e));
            renderCalendar();
            window.DayPilotUI?.showToast("Event rescheduled", "success");
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        }
    }

    async function deleteEvent(eventId, pillEl) {
        try {
            const resp = await fetch(`/api/calendar/events/${eventId}`, { method: "DELETE" });
            if (!resp.ok) throw new Error("Failed to delete event.");
            window.DayPilotUI?.deleteCollapse(pillEl, () => {
                allEvents = allEvents.filter((e) => e.id !== eventId);
                renderCalendar();
            });
            window.DayPilotUI?.showToast("Event deleted", "info");
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        }
    }

    form?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const eventId = Number(idInput.value);
        const payload = {
            title: titleInput.value.trim(),
            date: dateInput.value,
            start_time: startInput.value,
            end_time: endInput.value,
            location: locInput.value.trim(),
            description: descInput.value.trim(),
            sync_to_google: Boolean(syncGoogleCheckbox?.checked),
        };
        const saveBtn = document.getElementById("save-event-btn");
        window.DayPilotUI?.setButtonProgress(saveBtn, true, "Saving...");
        try {
            const resp = await fetch(
                eventId ? `/api/calendar/events/${eventId}` : "/api/calendar/events",
                {
                    method: eventId ? "PATCH" : "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(payload),
                }
            );
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || "Could not save event.");
            if (eventId) {
                allEvents = allEvents.map((ev) => (ev.id === eventId ? data.event : ev));
            } else {
                allEvents.push(data.event);
            }
            closeEventModal();
            renderCalendar();
            window.DayPilotUI?.showToast(eventId ? "Event updated" : "Event created", "success");
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        } finally {
            window.DayPilotUI?.setButtonProgress(saveBtn, false);
        }
    });

    freeTimeBtn?.addEventListener("click", async () => {
        if (!freeStripEl) return;
        if (!freeStripEl.hidden) {
            freeStripEl.hidden = true;
            return;
        }
        const dateIso = toIsoDate(selectedDate);
        try {
            const resp = await fetch(`/api/calendar/free-slots?date=${encodeURIComponent(dateIso)}`);
            const data = await resp.json();
            const slots = data.free_slots || [];
            freeStripEl.innerHTML = "";
            if (slots.length === 0) {
                freeStripEl.innerHTML = `<span class="text-sm">No open slots >= 30 mins within working hours on ${dateIso}.</span>`;
            } else {
                const label = document.createElement("span");
                label.className = "text-xs";
                label.style.fontWeight = "600";
                label.style.alignSelf = "center";
                label.textContent = `Available Focus Windows (${dateIso}):`;
                freeStripEl.appendChild(label);

                slots.forEach((slot) => {
                    const chip = document.createElement("button");
                    chip.type = "button";
                    chip.className = "btn btn-secondary btn-sm";
                    chip.textContent = `+ Block ${slot.start_time}–${slot.end_time} (${slot.duration_minutes}m)`;
                    chip.addEventListener("click", () => {
                        openEventModal({ defaultDate: dateIso });
                        titleInput.value = "Focus Block";
                        startInput.value = slot.start_time;
                        endInput.value = slot.end_time;
                    });
                    freeStripEl.appendChild(chip);
                });
            }
            freeStripEl.hidden = false;
        } catch {
            window.DayPilotUI?.showToast("Could not calculate free slots.", "error");
        }
    });

    syncBtn?.addEventListener("click", async () => {
        window.DayPilotUI?.setButtonProgress(syncBtn, true, "Syncing...");
        try {
            const resp = await fetch("/api/calendar/sync", { method: "POST" });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || "Sync failed.");
            allEvents = data.events || [];
            renderCalendar();
            window.DayPilotUI?.showToast(`Synced ${data.synced_count} Google Calendar events`, "success");
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        } finally {
            window.DayPilotUI?.setButtonProgress(syncBtn, false);
        }
    });

    newEventBtn?.addEventListener("click", () => openEventModal());
    closeModalBtn?.addEventListener("click", closeEventModal);
    cancelModalBtn?.addEventListener("click", closeEventModal);
    modal?.addEventListener("click", (e) => {
        if (e.target === modal) closeEventModal();
    });

    viewBtns.forEach((btn) => {
        btn.addEventListener("click", () => setActiveView(btn.getAttribute("data-view") || "day"));
    });

    prevBtn?.addEventListener("click", () => {
        if (currentView === "day") selectedDate.setDate(selectedDate.getDate() - 1);
        else if (currentView === "week") selectedDate.setDate(selectedDate.getDate() - 7);
        else selectedDate.setMonth(selectedDate.getMonth() - 1);
        renderCalendar();
    });
    nextBtn?.addEventListener("click", () => {
        if (currentView === "day") selectedDate.setDate(selectedDate.getDate() + 1);
        else if (currentView === "week") selectedDate.setDate(selectedDate.getDate() + 7);
        else selectedDate.setMonth(selectedDate.getMonth() + 1);
        renderCalendar();
    });
    todayBtn?.addEventListener("click", () => {
        selectedDate = new Date();
        renderCalendar();
    });

    loadEvents();
});
