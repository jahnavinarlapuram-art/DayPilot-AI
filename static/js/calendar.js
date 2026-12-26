/**
 * DayPilot AI - Calendar Page Script
 *
 * Renders empty daily time slots, weekly schedule grid, and monthly calendar
 * for the selected date without displaying fake events.
 */

document.addEventListener("DOMContentLoaded", () => {
    const periodTitle = document.getElementById("calendar-period-title");
    const daySlotsEl = document.getElementById("day-time-slots");
    const weekGridEl = document.getElementById("week-grid");
    const monthGridEl = document.getElementById("month-days-grid");

    const prevBtn = document.getElementById("cal-prev-btn");
    const todayBtn = document.getElementById("cal-today-btn");
    const nextBtn = document.getElementById("cal-next-btn");
    const viewBtns = document.querySelectorAll(".segment-btn[data-view]");

    if (!periodTitle || !daySlotsEl || !weekGridEl || !monthGridEl) return;

    let currentView = "day";
    let selectedDate = new Date();
    let calendarEvents = [];

    const statusTitleEl = document.getElementById("cal-status-title");
    const statusDescEl = document.getElementById("cal-status-desc");
    const connectBtn = document.getElementById("cal-connect-btn");
    const syncBtn = document.getElementById("cal-sync-btn");
    const disconnectBtn = document.getElementById("cal-disconnect-btn");
    const newEventBtn = document.getElementById("cal-new-event-btn");

    const eventModal = document.getElementById("event-modal");
    const modalTitle = document.getElementById("modal-title");
    const modalDate = document.getElementById("modal-date");
    const modalStart = document.getElementById("modal-start");
    const modalEnd = document.getElementById("modal-end");
    const modalLocation = document.getElementById("modal-location");
    const modalDesc = document.getElementById("modal-desc");
    const modalPreview = document.getElementById("modal-time-preview");
    const modalSaveBtn = document.getElementById("modal-save-btn");
    const modalDeleteBtn = document.getElementById("modal-delete-btn");
    const modalCloseBtn = document.getElementById("modal-close-btn");
    const modalCancelBtn = document.getElementById("modal-cancel-btn");
    let activeModalEvent = null;

    function openEventModal(ev) {
        if (!eventModal) {
            document.getElementById("cal-popup-overlay")?.remove();
            const overlay = document.createElement("div");
            overlay.id = "cal-popup-overlay";
            overlay.style.cssText = "position:fixed;inset:0;background:rgba(9,13,22,0.72);backdrop-filter:blur(4px);display:flex;align-items:center;justify-content:center;z-index:2000;padding:16px;";
            const box = document.createElement("div");
            box.style.cssText = "max-width:420px;width:100%;background:#131929;border:1px solid rgba(167,139,250,0.35);border-radius:14px;padding:20px;box-shadow:0 20px 50px rgba(0,0,0,0.5);color:#f8fafc;";
            const timeStr = ev.all_day ? "All Day (IST)" : `${format12h(ev.start_time)} – ${format12h(ev.end_time)} IST`;
            box.innerHTML = `
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
                    <div style="display:flex;align-items:center;gap:10px;">
                        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#a78bfa" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" style="flex-shrink:0;">
                            <rect x="3" y="4" width="18" height="18" rx="3" fill="rgba(139,92,246,0.18)"/>
                            <line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/>
                            <line x1="3" y1="10" x2="21" y2="10"/>
                            <path d="M12 14l1 2 2 1-2 1-1 2-1-2-2-1 2-1z" fill="#c4b5fd" stroke="none"/>
                        </svg>
                        <strong style="font-size:16px;color:#c4b5fd;">${ev.title || "(No Title)"}</strong>
                    </div>
                    <button type="button" class="btn btn-ghost btn-sm" id="close-detail-box">×</button>
                </div>
                <div style="font-size:13px;opacity:0.85;margin-bottom:4px;">📅 ${ev.event_date || ""}</div>
                <div style="font-size:13px;opacity:0.85;margin-bottom:4px;">🕒 ${timeStr}</div>
                ${ev.location ? `<div style="font-size:13px;opacity:0.85;margin-bottom:4px;">📍 ${ev.location}</div>` : ""}
                ${ev.description ? `<div style="font-size:13px;opacity:0.8;margin-top:10px;padding-top:10px;border-top:1px solid rgba(148,163,184,0.15);white-space:pre-wrap;line-height:1.5;">${ev.description}</div>` : ""}
            `;
            overlay.appendChild(box);
            document.body.appendChild(overlay);
            overlay.addEventListener("click", (e) => { if (e.target === overlay) overlay.remove(); });
            document.getElementById("close-detail-box")?.addEventListener("click", () => overlay.remove());
            return;
        }
        activeModalEvent = ev;
        modalTitle.value = ev.title || "";
        modalDate.value = ev.event_date || "";
        modalStart.value = ev.start_time || "09:00";
        modalEnd.value = ev.end_time || "10:00";
        modalLocation.value = ev.location || "";
        modalDesc.value = ev.description || "";
        modalPreview.textContent = ev.all_day
            ? `${ev.event_date} · All Day (IST)`
            : `${ev.event_date} · ${format12h(ev.start_time)} – ${format12h(ev.end_time)} IST`;
        const isGoogle = ev.source === "google" && ev.id;
        modalSaveBtn.hidden = !isGoogle;
        modalDeleteBtn.hidden = !isGoogle;
        eventModal.hidden = false;
    }

    function closeEventModal() {
        if (eventModal) eventModal.hidden = true;
        activeModalEvent = null;
    }

    modalCloseBtn?.addEventListener("click", closeEventModal);
    modalCancelBtn?.addEventListener("click", closeEventModal);
    modalSaveBtn?.addEventListener("click", async () => {
        if (!activeModalEvent || !activeModalEvent.id) return;
        const r = await fetch(`/api/events/${encodeURIComponent(activeModalEvent.id)}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                title: modalTitle.value,
                event_date: modalDate.value,
                start_time: modalStart.value,
                end_time: modalEnd.value,
                location: modalLocation.value,
                description: modalDesc.value,
                all_day: Boolean(activeModalEvent.all_day),
            }),
        });
        if (r.ok) {
            closeEventModal();
            loadCalendarData();
        }
    });
    modalDeleteBtn?.addEventListener("click", async () => {
        if (!activeModalEvent || !activeModalEvent.id) return;
        if (!confirm(`Delete "${activeModalEvent.title}" from Google Calendar?`)) return;
        const r = await fetch(`/api/events/${encodeURIComponent(activeModalEvent.id)}`, {
            method: "DELETE",
        });
        if (r.ok) {
            closeEventModal();
            loadCalendarData();
        }
    });

    const EVENT_PALETTE = [
        { bg: "rgba(16, 185, 129, 0.14)", border: "#10b981", text: "#6ee7b7" }, // emerald
        { bg: "rgba(245, 158, 11, 0.14)", border: "#f59e0b", text: "#fcd34d" }, // amber
        { bg: "rgba(59, 130, 246, 0.16)", border: "#3b82f6", text: "#93c5fd" }, // blue
        { bg: "rgba(244, 63, 94, 0.15)", border: "#f43f5e", text: "#fda4af" },  // rose
        { bg: "rgba(6, 182, 212, 0.15)", border: "#06b6d4", text: "#67e8f9" },  // cyan
        { bg: "rgba(139, 92, 246, 0.18)", border: "#8b5cf6", text: "#c4b5fd" }, // purple
    ];

    function getEventStyle(ev, idx) {
        const key = (ev.title || "").length + idx;
        return EVENT_PALETTE[key % EVENT_PALETTE.length];
    }

    function updateCalendarKPIsAndUpcoming() {
        const now = new Date();
        const todayStr = toDateStr(now);
        const weekStart = getStartOfWeek(now);
        const weekEnd = new Date(weekStart);
        weekEnd.setDate(weekStart.getDate() + 6);
        const weekStartStr = toDateStr(weekStart);
        const weekEndStr = toDateStr(weekEnd);

        const totalEl = document.getElementById("cal-kpi-total");
        const weekEl = document.getElementById("cal-kpi-week");
        const upEl = document.getElementById("cal-kpi-upcoming");
        const impEl = document.getElementById("cal-kpi-important");

        const weekCount = calendarEvents.filter((e) => e.event_date >= weekStartStr && e.event_date <= weekEndStr).length;
        const nowHHMM = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
        const upcoming = calendarEvents
            .filter((e) => e.event_date > todayStr || (e.event_date === todayStr && (e.all_day || (e.end_time || "23:59") > nowHHMM)))
            .sort((a, b) => (a.event_date + a.start_time).localeCompare(b.event_date + b.start_time));
        const impCount = calendarEvents.filter((e) => /urgent|important|deadline|exam|meeting/i.test(e.title || "")).length;

        if (totalEl) totalEl.textContent = String(calendarEvents.length);
        if (weekEl) weekEl.textContent = String(weekCount);
        if (upEl) upEl.textContent = String(upcoming.length);
        if (impEl) impEl.textContent = String(impCount);

        const upList = document.getElementById("upcoming-events-list");
        if (!upList) return;
        upList.innerHTML = "";
        if (upcoming.length === 0) {
            upList.innerHTML = `<div style="font-size:12px;opacity:0.7;">No upcoming events.</div>`;
            return;
        }
        upcoming.slice(0, 12).forEach((ev, idx) => {
            const pal = getEventStyle(ev, idx);
            const row = document.createElement("div");
            row.style.padding = "8px 10px";
            row.style.borderRadius = "8px";
            row.style.background = pal.bg;
            row.style.borderLeft = `3px solid ${pal.border}`;
            row.style.cursor = "pointer";
            row.style.display = "flex";
            row.style.justifyContent = "space-between";
            row.style.alignItems = "center";
            row.style.gap = "6px";
            const timeStr = ev.all_day ? "All Day" : `${format12h(ev.start_time)} – ${format12h(ev.end_time)} IST`;
            row.innerHTML = `<div style="min-width:0;"><div style="font-weight:600;font-size:12px;color:${pal.text};overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${ev.title}</div><div style="font-size:11px;opacity:0.75;">${ev.event_date} · ${timeStr}</div></div>`;
            if (ev.id) {
                const btnBox = document.createElement("div");
                btnBox.style.display = "flex";
                btnBox.style.gap = "4px";
                btnBox.style.flexShrink = "0";

                const editBtn = document.createElement("button");
                editBtn.type = "button";
                editBtn.className = "btn btn-ghost btn-sm";
                editBtn.textContent = "Edit";
                editBtn.addEventListener("click", async (e) => {
                    e.stopPropagation();
                    const newTitle = prompt("Edit title:", ev.title);
                    if (!newTitle) return;
                    const newDate = prompt("Edit date (YYYY-MM-DD):", ev.event_date) || ev.event_date;
                    const newStart = parseTimeTo24h(prompt("Edit start time (e.g. 2:00 PM):", format12h(ev.start_time)) || ev.start_time);
                    const newEnd = parseTimeTo24h(prompt("Edit end time (e.g. 3:00 PM):", format12h(ev.end_time)) || ev.end_time);
                    const r = await fetch(`/api/events/${encodeURIComponent(ev.id)}`, {
                        method: "PUT",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({
                            title: newTitle,
                            event_date: newDate,
                            start_time: newStart,
                            end_time: newEnd,
                            location: ev.location || "",
                            description: ev.description || "",
                        }),
                    });
                    if (r.ok) loadCalendarData();
                });

                const del = document.createElement("button");
                del.type = "button";
                del.className = "btn btn-ghost btn-sm";
                del.textContent = "×";
                del.title = "Delete event";
                del.addEventListener("click", async (e) => {
                    e.stopPropagation();
                    if (!confirm(`Delete "${ev.title}" from Google Calendar?`)) return;
                    const r = await fetch(`/api/events/${encodeURIComponent(ev.id)}`, { method: "DELETE" });
                    if (r.ok) loadCalendarData();
                });

                btnBox.appendChild(editBtn);
                btnBox.appendChild(del);
                row.appendChild(btnBox);
            }
            row.addEventListener("click", () => openEventModal(ev));
            upList.appendChild(row);
        });
    }

    function toDateStr(d) {
        const y = d.getFullYear();
        const m = String(d.getMonth() + 1).padStart(2, "0");
        const day = String(d.getDate()).padStart(2, "0");
        return `${y}-${m}-${day}`;
    }

    function format12h(hhmm) {
        if (!hhmm) return "";
        const [hStr, mStr] = hhmm.split(":");
        let h = parseInt(hStr, 10);
        const suffix = h >= 12 ? "PM" : "AM";
        h = h % 12 || 12;
        return `${h}:${mStr} ${suffix}`;
    }

    async function loadCalendarData() {
        try {
            const [sResp, eResp] = await Promise.all([
                fetch("/api/calendar/status"),
                fetch("/api/events"),
            ]);
            if (sResp.ok) {
                const sData = await sResp.json();
                const bannerContent = document.querySelector("#cal-auth-banner .info-banner-content");
                if (bannerContent) bannerContent.hidden = sData.connected;
                if (connectBtn) connectBtn.hidden = sData.connected;
                if (syncBtn) syncBtn.hidden = !sData.connected;
                if (disconnectBtn) disconnectBtn.hidden = !sData.connected;
            }
            if (eResp.ok) {
                const eData = await eResp.json();
                const rawEvents = Array.isArray(eData.events) ? eData.events : [];
                const seen = new Set();
                calendarEvents = rawEvents.filter((ev) => {
                    const key = `${(ev.title || "").trim().toLowerCase()}|${ev.event_date || ""}|${ev.start_time || ""}`;
                    if (seen.has(key)) return false;
                    seen.add(key);
                    return true;
                });
                const emptyEl = document.querySelector("#view-month")?.nextElementSibling;
                if (emptyEl) emptyEl.hidden = calendarEvents.length > 0;
                updateCalendarKPIsAndUpcoming();
            }
        } catch {}
        renderCalendar();
    }

    const START_HOUR = 0; // 12:00 AM
    const END_HOUR = 23;  // 11:00 PM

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

    function renderDayView() {
        daySlotsEl.innerHTML = "";
        daySlotsEl.style.display = "grid";
        daySlotsEl.style.gridTemplateColumns = "repeat(auto-fill, minmax(220px, 1fr))";
        daySlotsEl.style.gap = "10px";
        const targetDate = toDateStr(selectedDate);
        const dayEvents = calendarEvents.filter((e) => e.event_date === targetDate);
        const now = new Date();
        const isToday = isSameDay(selectedDate, now);
        const currentHour = now.getHours();

        for (let hour = START_HOUR; hour <= END_HOUR; hour++) {
            const row = document.createElement("div");
            row.className = "time-slot-row";
            row.style.minWidth = "0";
            row.style.overflow = "hidden";
            if (isToday && hour === currentHour) {
                row.style.background = "rgba(139, 92, 246, 0.08)";
                row.style.borderRadius = "8px";
            }

            const label = document.createElement("div");
            label.className = "time-slot-label";
            label.textContent = formatHour(hour);

            const content = document.createElement("div");
            content.className = "time-slot-content";

            const slotEvents = dayEvents.filter((ev) => {
                if (ev.all_day) return hour === START_HOUR;
                const evHour = parseInt((ev.start_time || "09:00").split(":")[0], 10);
                return evHour === hour;
            });

            if (slotEvents.length === 0) {
                content.textContent = "Available time slot";
                content.style.cursor = "pointer";
                content.title = "Click to schedule an event in this slot";
                content.addEventListener("click", async () => {
                    const title = prompt("Event title:");
                    if (!title) return;
                    const defaultStart = formatHour(hour).replace(":00 ", ":00 ");
                    const defaultEnd = formatHour((hour + 1) % 24).replace(":00 ", ":00 ");
                    const start_time = parseTimeTo24h(prompt("Start time (e.g. 2:00 PM):", defaultStart) || defaultStart);
                    const end_time = parseTimeTo24h(prompt("End time (e.g. 3:00 PM):", defaultEnd) || defaultEnd);
                    const r = await fetch("/api/events", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ title, event_date: targetDate, start_time, end_time }),
                    });
                    if (r.ok) loadCalendarData();
                });
            } else {
                content.innerHTML = "";
                slotEvents.forEach((ev, idx) => {
                    const pal = getEventStyle(ev, idx);
                    const card = document.createElement("div");
                    card.style.padding = "8px 12px";
                    card.style.borderRadius = "8px";
                    card.style.background = pal.bg;
                    card.style.borderLeft = `3px solid ${pal.border}`;
                    card.style.marginBottom = "4px";
                    card.style.display = "flex";
                    card.style.flexWrap = "wrap";
                    card.style.gap = "6px";
                    card.style.justifyContent = "space-between";
                    card.style.alignItems = "center";
                    card.style.cursor = "pointer";
                    card.title = ev.title;
                    card.addEventListener("click", () => openEventModal(ev));
                    const timeStr = ev.all_day
                        ? "All Day"
                        : `${format12h(ev.start_time)} – ${format12h(ev.end_time)} IST`;
                    card.innerHTML = `<div><strong style="color:${pal.text};">${ev.title}</strong> <span style="font-size:12px;opacity:0.8;">(${timeStr})</span>${ev.location ? `<div style="font-size:12px;opacity:0.7;">📍 ${ev.location}</div>` : ""}</div>`;
                    if (ev.id) {
                        const actionsWrap = document.createElement("div");
                        actionsWrap.style.display = "flex";
                        actionsWrap.style.gap = "6px";

                        const editBtn = document.createElement("button");
                        editBtn.type = "button";
                        editBtn.className = "btn btn-ghost btn-sm";
                        editBtn.textContent = "Edit";
                        editBtn.addEventListener("click", async (e) => {
                            e.stopPropagation();
                            const newTitle = prompt("Edit title:", ev.title);
                            if (!newTitle) return;
                            const newDate = prompt("Edit date (YYYY-MM-DD):", ev.event_date) || ev.event_date;
                            const newStart = parseTimeTo24h(prompt("Edit start time (e.g. 2:00 PM):", format12h(ev.start_time)) || ev.start_time);
                            const newEnd = parseTimeTo24h(prompt("Edit end time (e.g. 3:00 PM):", format12h(ev.end_time)) || ev.end_time);
                            const r = await fetch(`/api/events/${encodeURIComponent(ev.id)}`, {
                                method: "PUT",
                                headers: { "Content-Type": "application/json" },
                                body: JSON.stringify({
                                    title: newTitle,
                                    event_date: newDate,
                                    start_time: newStart,
                                    end_time: newEnd,
                                    location: ev.location || "",
                                    description: ev.description || "",
                                }),
                            });
                            if (r.ok) loadCalendarData();
                        });

                        const delBtn = document.createElement("button");
                        delBtn.type = "button";
                        delBtn.className = "btn btn-ghost btn-sm";
                        delBtn.textContent = "Delete";
                        delBtn.addEventListener("click", async (e) => {
                            e.stopPropagation();
                            if (!confirm(`Delete "${ev.title}" from Google Calendar?`)) return;
                            const r = await fetch(`/api/events/${encodeURIComponent(ev.id)}`, { method: "DELETE" });
                            if (r.ok) loadCalendarData();
                        });

                        actionsWrap.appendChild(editBtn);
                        actionsWrap.appendChild(delBtn);
                        card.appendChild(actionsWrap);
                    }
                    content.appendChild(card);
                });
            }

            row.appendChild(label);
            row.appendChild(content);
            daySlotsEl.appendChild(row);
        }
    }

    function renderWeekView() {
        weekGridEl.innerHTML = "";
        const today = new Date();
        const weekStart = getStartOfWeek(selectedDate);

        // Header row
        const headerRow = document.createElement("div");
        headerRow.className = "week-header-row";

        const corner = document.createElement("div");
        corner.className = "week-time-cell";
        corner.textContent = "Time";
        headerRow.appendChild(corner);

        for (let i = 0; i < 7; i++) {
            const dayDate = new Date(weekStart);
            dayDate.setDate(weekStart.getDate() + i);

            const dayHead = document.createElement("div");
            dayHead.className = "week-day-head";
            if (isSameDay(dayDate, today)) {
                dayHead.classList.add("today");
            }
            dayHead.textContent = dayDate.toLocaleDateString(undefined, {
                weekday: "short",
                month: "numeric",
                day: "numeric",
            });
            headerRow.appendChild(dayHead);
        }
        weekGridEl.appendChild(headerRow);

        // Time rows
        for (let hour = START_HOUR; hour <= END_HOUR; hour += 2) {
            const bodyRow = document.createElement("div");
            bodyRow.className = "week-body-row";

            const timeCell = document.createElement("div");
            timeCell.className = "week-time-cell";
            const now = new Date();
            const isNowRow = now.getHours() >= hour && now.getHours() < hour + 2;
            if (isNowRow) {
                timeCell.innerHTML = `<span style="background:#8b5cf6;color:#fff;padding:2px 6px;border-radius:6px;font-size:11px;font-weight:600;">${format12h(`${now.getHours()}:${String(now.getMinutes()).padStart(2, "0")}`)}</span>`;
            } else {
                timeCell.textContent = formatHour(hour);
            }
            bodyRow.appendChild(timeCell);

            for (let i = 0; i < 7; i++) {
                const slot = document.createElement("div");
                slot.className = "week-slot-cell";
                const colDate = new Date(weekStart);
                colDate.setDate(weekStart.getDate() + i);
                const colDateStr = toDateStr(colDate);
                const slotEvents = calendarEvents.filter((ev) => {
                    if (ev.event_date !== colDateStr) return false;
                    if (ev.all_day) return hour === START_HOUR;
                    const evH = parseInt((ev.start_time || "09:00").split(":")[0], 10);
                    return evH >= hour && evH < hour + 2;
                });
                slotEvents.forEach((ev, idx) => {
                    const pal = getEventStyle(ev, idx);
                    const pill = document.createElement("div");
                    pill.style.fontSize = "11px";
                    pill.style.padding = "4px 7px";
                    pill.style.borderRadius = "6px";
                    pill.style.background = pal.bg;
                    pill.style.borderLeft = `3px solid ${pal.border}`;
                    pill.style.color = pal.text;
                    pill.style.marginBottom = "3px";
                    pill.style.overflow = "hidden";
                    pill.style.textOverflow = "ellipsis";
                    pill.style.whiteSpace = "nowrap";
                    pill.style.cursor = "pointer";
                    const timeLabel = ev.all_day ? "All Day" : `${format12h(ev.start_time)} – ${format12h(ev.end_time)} IST`;
                    pill.title = `${ev.title} (${timeLabel})`;
                    pill.textContent = ev.all_day ? ev.title : `${format12h(ev.start_time)} ${ev.title}`;
                    pill.addEventListener("click", (e) => {
                        e.stopPropagation();
                        openEventModal(ev);
                    });
                    slot.appendChild(pill);
                });
                bodyRow.appendChild(slot);
            }

            weekGridEl.appendChild(bodyRow);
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

    function renderMonthView() {
        monthGridEl.innerHTML = "";
        const today = new Date();

        const year = selectedDate.getFullYear();
        const month = selectedDate.getMonth();
        const firstDayOfMonth = new Date(year, month, 1);
        const startOffset = firstDayOfMonth.getDay();
        const gridStart = new Date(year, month, 1 - startOffset);

        for (let i = 0; i < 42; i++) {
            const cellDate = new Date(gridStart);
            cellDate.setDate(gridStart.getDate() + i);

            const cell = document.createElement("button");
            cell.type = "button";
            cell.className = "month-day-cell";
            cell.setAttribute(
                "aria-label",
                cellDate.toLocaleDateString(undefined, {
                    weekday: "long",
                    month: "long",
                    day: "numeric",
                    year: "numeric",
                })
            );

            if (cellDate.getMonth() !== month) {
                cell.classList.add("other-month");
            }
            if (isSameDay(cellDate, today)) {
                cell.classList.add("today");
            }
            if (isSameDay(cellDate, selectedDate)) {
                cell.classList.add("selected");
            }

            const num = document.createElement("span");
            num.className = "month-day-number";
            num.textContent = String(cellDate.getDate());

            cell.appendChild(num);
            cell.style.minWidth = "0";
            cell.style.overflow = "hidden";
            const dayStr = toDateStr(cellDate);
            const dayEvs = calendarEvents.filter((ev) => ev.event_date === dayStr);
            dayEvs.slice(0, 3).forEach((ev, idx) => {
                const pal = getEventStyle(ev, idx);
                const pill = document.createElement("div");
                pill.style.fontSize = "10px";
                pill.style.padding = "2px 6px";
                pill.style.marginTop = "3px";
                pill.style.borderRadius = "4px";
                pill.style.background = pal.bg;
                pill.style.borderLeft = `2px solid ${pal.border}`;
                pill.style.color = pal.text;
                pill.style.overflow = "hidden";
                pill.style.textOverflow = "ellipsis";
                pill.style.whiteSpace = "nowrap";
                pill.style.cursor = "pointer";
                const mTime = ev.all_day ? "All Day" : `${format12h(ev.start_time)} – ${format12h(ev.end_time)} IST`;
                pill.title = `${ev.title} (${mTime})`;
                pill.textContent = ev.all_day ? ev.title : `${format12h(ev.start_time)} ${ev.title}`;
                pill.addEventListener("click", (e) => {
                    e.stopPropagation();
                    openEventModal(ev);
                });
                cell.appendChild(pill);
            });
            if (dayEvs.length > 3) {
                const more = document.createElement("div");
                more.style.fontSize = "10px";
                more.style.opacity = "0.7";
                more.textContent = `+${dayEvs.length - 3} more`;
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
            const startStr = start.toLocaleDateString(undefined, { month: "short", day: "numeric" });
            const endStr = end.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
            periodTitle.textContent = `${startStr} – ${endStr}`;
        } else {
            periodTitle.textContent = selectedDate.toLocaleDateString(undefined, {
                month: "long",
                year: "numeric",
            });
        }
    }

    function renderCalendar() {
        updatePeriodTitle();
        renderDayView();
        renderWeekView();
        renderMonthView();

        document.querySelectorAll(".calendar-view-container").forEach((el) => {
            el.classList.remove("active");
        });
        const activeContainer = document.getElementById(`view-${currentView}`);
        if (activeContainer) {
            activeContainer.classList.add("active");
        }
    }

    viewBtns.forEach((btn) => {
        btn.addEventListener("click", () => {
            setActiveView(btn.getAttribute("data-view") || "day");
        });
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

    syncBtn?.addEventListener("click", () => {
        loadCalendarData();
    });

    function parseTimeTo24h(val) {
        if (!val) return "10:00";
        const m = val.trim().match(/^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$/i);
        if (!m) return val.trim();
        let h = parseInt(m[1], 10);
        const min = m[2] || "00";
        const mer = (m[3] || "").toLowerCase();
        if (mer === "pm" && h < 12) h += 12;
        if (mer === "am" && h === 12) h = 0;
        return `${String(h).padStart(2, "0")}:${min}`;
    }

    newEventBtn?.addEventListener("click", async () => {
        const title = prompt("Event title:");
        if (!title) return;
        const event_date = prompt("Date (YYYY-MM-DD):", toDateStr(selectedDate)) || toDateStr(selectedDate);
        const startRaw = prompt("Start time (e.g. 2:00 PM or 14:00):", "10:00 AM") || "10:00 AM";
        const endRaw = prompt("End time (e.g. 3:00 PM or 15:00):", "11:00 AM") || "11:00 AM";
        const start_time = parseTimeTo24h(startRaw);
        const end_time = parseTimeTo24h(endRaw);
        const r = await fetch("/api/events", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ title, event_date, start_time, end_time }),
        });
        if (r.ok) loadCalendarData();
    });

    renderCalendar();
    loadCalendarData();
});
