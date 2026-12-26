/**
 * DayPilot — Global Application Shell Script
 *
 * Initializes theme state + Dark Mode Wipe toggle, live date, responsive
 * mobile sidebar drawer, global search expand (⌘K / Ctrl+K), and UI utilities.
 */

document.addEventListener("DOMContentLoaded", () => {
    initThemeToggle();
    initLiveDate();
    initMobileSidebar();
    initGlobalQuickNav();

    if (window.DayPilotUI) {
        window.DayPilotUI.initOdometers();
        window.DayPilotUI.initSquashToggles();
        window.DayPilotUI.initVelocityTilt();
    }
});

function initThemeToggle() {
    const toggleBtn = document.getElementById("theme-toggle-btn");
    const applyTheme = (theme) => {
        document.documentElement.setAttribute("data-theme", theme);
        try {
            localStorage.setItem("daypilot_theme", theme);
        } catch {
            // Ignore storage errors
        }
        window.dispatchEvent(new CustomEvent("daypilot:theme", { detail: { theme } }));
    };

    if (!toggleBtn) return;

    toggleBtn.addEventListener("click", () => {
        const current = document.documentElement.getAttribute("data-theme") || "light";
        const next = current === "dark" ? "light" : "dark";
        if (window.DayPilotUI?.themeWipe) {
            window.DayPilotUI.themeWipe(next, toggleBtn, applyTheme);
        } else {
            applyTheme(next);
        }
    });
}

function initLiveDate() {
    const dateElement = document.getElementById("live-current-date");
    if (!dateElement) return;

    const now = new Date();
    dateElement.textContent = now.toLocaleDateString(undefined, {
        weekday: "long",
        month: "long",
        day: "numeric",
        year: "numeric",
    });
}

function initMobileSidebar() {
    const sidebar = document.getElementById("app-sidebar");
    const backdrop = document.getElementById("sidebar-backdrop");
    const openBtn = document.getElementById("mobile-menu-btn");
    const closeBtn = document.getElementById("sidebar-close-btn");

    if (!sidebar || !backdrop || !openBtn || !closeBtn) return;

    const navLinks = sidebar.querySelectorAll(".nav-item");
    const desktopQuery = window.matchMedia("(min-width: 1025px)");

    const setMenuState = (isOpen) => {
        sidebar.classList.toggle("open", isOpen);
        backdrop.classList.toggle("visible", isOpen);
        openBtn.setAttribute("aria-expanded", String(isOpen));
        backdrop.setAttribute("aria-hidden", String(!isOpen));
        document.body.style.overflow = isOpen ? "hidden" : "";
    };

    openBtn.addEventListener("click", () => {
        setMenuState(!sidebar.classList.contains("open"));
    });

    closeBtn.addEventListener("click", () => setMenuState(false));
    backdrop.addEventListener("click", () => setMenuState(false));

    navLinks.forEach((link) => {
        link.addEventListener("click", () => {
            if (!desktopQuery.matches) setMenuState(false);
        });
    });

    desktopQuery.addEventListener("change", (event) => {
        if (event.matches && sidebar.classList.contains("open")) {
            setMenuState(false);
        }
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && sidebar.classList.contains("open")) {
            setMenuState(false);
            openBtn.focus();
        }
    });
}

function initGlobalQuickNav() {
    // ⌘K / Ctrl+K opens page search if present, or jumps to AI Assistant
    document.addEventListener("keydown", (event) => {
        if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
            const pageSearch = document.querySelector(".search-expand");
            if (pageSearch) {
                event.preventDefault();
                pageSearch.classList.add("expanded");
                pageSearch.querySelector(".search-expand-input")?.focus();
            }
        }
    });

    // Avatar Fan-out click toggle for touch devices
    document.querySelectorAll(".avatar-fan").forEach((fan) => {
        fan.addEventListener("click", () => {
            fan.classList.toggle("is-fanned");
        });
    });
}
