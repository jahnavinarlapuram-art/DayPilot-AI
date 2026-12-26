/**
 * DayPilot — Settings & Integrations Controller
 *
 * Manages theme selection with Dark Mode Wipe, Reduce Motion Toggle Squash,
 * server-side credential updates (write-only), live LLM connection testing
 * (Button to Progress), and Hold-to-Confirm Google account disconnection.
 */

document.addEventListener("DOMContentLoaded", () => {
    const navItems = document.querySelectorAll("[data-settings-tab]");
    const panels = document.querySelectorAll("[data-settings-panel]");
    const themeBtns = document.querySelectorAll("[data-theme-choice]");
    const reducedMotionBtn = document.getElementById("pref-reduced-motion");
    const workhoursForm = document.getElementById("workhours-form");
    const googleCredsForm = document.getElementById("google-creds-form");
    const googleDisconnectBtn = document.getElementById("google-disconnect-btn");
    const llmForm = document.getElementById("llm-settings-form");
    const testLlmBtn = document.getElementById("test-llm-btn");
    const privacyClearBtn = document.getElementById("privacy-clear-history-btn");

    function activateTab(tabName) {
        navItems.forEach((item) => {
            item.classList.toggle("active", item.getAttribute("data-settings-tab") === tabName);
        });
        panels.forEach((panel) => {
            panel.classList.toggle("active", panel.getAttribute("data-settings-panel") === tabName);
        });
        try {
            sessionStorage.setItem("daypilot_settings_tab", tabName);
        } catch {}
    }

    navItems.forEach((item) => {
        item.addEventListener("click", () => {
            activateTab(item.getAttribute("data-settings-tab") || "appearance");
        });
    });

    try {
        const savedTab = sessionStorage.getItem("daypilot_settings_tab");
        if (savedTab && document.querySelector(`[data-settings-tab="${savedTab}"]`)) {
            activateTab(savedTab);
        }
    } catch {}

    if (privacyClearBtn && window.DayPilotUI?.attachHoldToConfirm) {
        window.DayPilotUI.attachHoldToConfirm(privacyClearBtn, {
            holdMs: 800,
            onConfirm: async () => {
                try {
                    const resp = await fetch("/api/assistant/history", { method: "DELETE" });
                    if (!resp.ok) throw new Error("Failed to clear history.");
                    window.DayPilotUI?.showToast("Assistant history cleared", "info");
                } catch (err) {
                    window.DayPilotUI?.showToast(err.message, "error");
                }
            },
        });
    }

    function syncThemeButtons() {
        const current = document.documentElement.getAttribute("data-theme") || "light";
        themeBtns.forEach((btn) => {
            btn.classList.toggle("active", btn.getAttribute("data-theme-choice") === current);
        });
    }

    syncThemeButtons();
    window.addEventListener("daypilot:theme", syncThemeButtons);

    themeBtns.forEach((btn) => {
        btn.addEventListener("click", () => {
            const target = btn.getAttribute("data-theme-choice") || "light";
            const apply = (theme) => {
                document.documentElement.setAttribute("data-theme", theme);
                try {
                    localStorage.setItem("daypilot_theme", theme);
                } catch {}
                syncThemeButtons();
            };
            if (window.DayPilotUI?.themeWipe) {
                window.DayPilotUI.themeWipe(target, btn, apply);
            } else {
                apply(target);
            }
        });
    });

    reducedMotionBtn?.addEventListener("squash:change", async (e) => {
        const enabled = Boolean(e.detail?.checked);
        document.documentElement.classList.toggle("reduce-motion", enabled);
        try {
            await fetch("/api/settings/preferences", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ reduced_motion: enabled ? "true" : "false" }),
            });
            window.DayPilotUI?.showToast(
                enabled ? "Reduced motion enabled" : "Full motion enabled",
                "info"
            );
        } catch {
            window.DayPilotUI?.showToast("Could not save motion preference.", "error");
        }
    });

    workhoursForm?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const btn = document.getElementById("save-workhours-btn");
        window.DayPilotUI?.setButtonProgress(btn, true, "Saving...");
        try {
            const resp = await fetch("/api/settings/preferences", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    workday_start: document.getElementById("pref-workday-start")?.value || "09:00",
                    workday_end: document.getElementById("pref-workday-end")?.value || "18:00",
                }),
            });
            if (!resp.ok) throw new Error("Failed to save schedule hours.");
            window.DayPilotUI?.showToast("Working hours updated", "success");
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        } finally {
            window.DayPilotUI?.setButtonProgress(btn, false);
        }
    });

    googleCredsForm?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const clientId = document.getElementById("cred-google-id")?.value.trim();
        const clientSecret = document.getElementById("cred-google-secret")?.value.trim();
        const payload = {};
        if (clientId) payload.GOOGLE_CLIENT_ID = clientId;
        if (clientSecret) payload.GOOGLE_CLIENT_SECRET = clientSecret;

        if (Object.keys(payload).length === 0) {
            window.DayPilotUI?.showToast("Enter a Client ID or Secret to update.", "info");
            return;
        }

        const btn = document.getElementById("save-google-creds-btn");
        window.DayPilotUI?.setButtonProgress(btn, true, "Saving...");
        try {
            const resp = await fetch("/api/settings/credentials", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            if (!resp.ok) throw new Error("Could not save OAuth keys.");
            window.DayPilotUI?.showToast("Google OAuth credentials saved. Reloading...", "success");
            setTimeout(() => window.location.reload(), 700);
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        } finally {
            window.DayPilotUI?.setButtonProgress(btn, false);
        }
    });

    if (googleDisconnectBtn && window.DayPilotUI?.attachHoldToConfirm) {
        window.DayPilotUI.attachHoldToConfirm(googleDisconnectBtn, {
            holdMs: 800,
            onConfirm: async () => {
                try {
                    const resp = await fetch("/auth/google/disconnect", { method: "POST" });
                    if (!resp.ok) throw new Error("Disconnect failed.");
                    window.DayPilotUI?.showToast("Google account disconnected", "info");
                    setTimeout(() => window.location.reload(), 600);
                } catch (err) {
                    window.DayPilotUI?.showToast(err.message, "error");
                }
            },
        });
    }

    llmForm?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const btn = document.getElementById("save-llm-settings-btn");
        window.DayPilotUI?.setButtonProgress(btn, true, "Saving...");

        try {
            await fetch("/api/settings/preferences", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    llm_provider: document.getElementById("pref-llm-provider")?.value || "auto",
                    openai_model: document.getElementById("pref-openai-model")?.value.trim() || "gpt-4o-mini",
                    gemini_model: document.getElementById("pref-gemini-model")?.value.trim() || "gemini-2.5-flash",
                    ollama_model: document.getElementById("pref-ollama-model")?.value.trim() || "llama3.2",
                }),
            });

            const credPayload = {};
            const openaiKey = document.getElementById("cred-openai-key")?.value.trim();
            const geminiKey = document.getElementById("cred-gemini-key")?.value.trim();
            if (openaiKey) credPayload.OPENAI_API_KEY = openaiKey;
            if (geminiKey) credPayload.GEMINI_API_KEY = geminiKey;

            if (Object.keys(credPayload).length > 0) {
                await fetch("/api/settings/credentials", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(credPayload),
                });
            }

            window.DayPilotUI?.showToast("AI configuration saved", "success");
            setTimeout(() => window.location.reload(), 650);
        } catch (err) {
            window.DayPilotUI?.showToast(err.message || "Failed to save AI settings.", "error");
        } finally {
            window.DayPilotUI?.setButtonProgress(btn, false);
        }
    });

    testLlmBtn?.addEventListener("click", async () => {
        window.DayPilotUI?.setButtonProgress(testLlmBtn, true, "Testing...");
        try {
            const resp = await fetch("/api/settings/test-llm", { method: "POST" });
            const data = await resp.json();
            if (!resp.ok || !data.ok) {
                throw new Error(data.error || "Connection test failed.");
            }
            window.DayPilotUI?.showToast(data.message || "AI connection verified!", "success");
        } catch (err) {
            window.DayPilotUI?.showToast(err.message, "error");
        } finally {
            window.DayPilotUI?.setButtonProgress(testLlmBtn, false);
        }
    });
});
