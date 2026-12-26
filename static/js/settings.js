document.addEventListener("DOMContentLoaded", () => {
    const navButtons = document.querySelectorAll(".settings-nav-btn[data-section]");
    const panels = document.querySelectorAll(".settings-panel");
    const toast = document.getElementById("settings-toast");

    function showToast(message, type = "success") {
        if (!toast) return;
        toast.textContent = message;
        toast.className = `settings-toast ${type}`;
        setTimeout(() => {
            toast.className = "settings-toast";
        }, 4500);
    }

    function setLoading(btn, isLoading, defaultText) {
        if (!btn) return;
        btn.disabled = isLoading;
        btn.textContent = isLoading ? "Saving..." : defaultText;
    }

    // Section switching
    navButtons.forEach((btn) => {
        btn.addEventListener("click", () => {
            const target = btn.dataset.section;
            navButtons.forEach((b) => b.classList.remove("active"));
            panels.forEach((p) => p.classList.remove("active"));
            btn.classList.add("active");
            const panel = document.getElementById(`section-${target}`);
            if (panel) panel.classList.add("active");
        });
    });

    // Profile Edit / Save / Cancel
    const editBtn = document.getElementById("edit-profile-btn");
    const cancelBtn = document.getElementById("cancel-profile-btn");
    const saveProfileBtn = document.getElementById("save-profile-btn");
    const profileInputs = document.querySelectorAll("#profile-form input");
    const originalProfile = {};
    profileInputs.forEach((inp) => {
        originalProfile[inp.name] = inp.value;
    });

    if (editBtn) {
        editBtn.addEventListener("click", () => {
            profileInputs.forEach((inp) => (inp.disabled = false));
            editBtn.style.display = "none";
            saveProfileBtn.style.display = "inline-flex";
            cancelBtn.style.display = "inline-flex";
        });
    }

    if (cancelBtn) {
        cancelBtn.addEventListener("click", () => {
            profileInputs.forEach((inp) => {
                inp.value = originalProfile[inp.name] || "";
                inp.disabled = true;
            });
            editBtn.style.display = "inline-flex";
            saveProfileBtn.style.display = "none";
            cancelBtn.style.display = "none";
        });
    }

    const profileForm = document.getElementById("profile-form");
    if (profileForm) {
        profileForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            setLoading(saveProfileBtn, true, "Save Changes");
            try {
                const res = await fetch("/api/settings/profile", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        name: profileForm.name.value,
                        email: profileForm.email.value,
                        phone: profileForm.phone.value,
                    }),
                });
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || "Failed to update profile.");
                profileInputs.forEach((inp) => {
                    originalProfile[inp.name] = inp.value;
                    inp.disabled = true;
                });
                editBtn.style.display = "inline-flex";
                saveProfileBtn.style.display = "none";
                cancelBtn.style.display = "none";
                showToast(data.message || "Profile updated.", "success");
            } catch (err) {
                showToast(err.message, "error");
            } finally {
                setLoading(saveProfileBtn, false, "Save Changes");
            }
        });
    }

    // Show/Hide Password & Strength Indicator
    document.querySelectorAll(".toggle-pw-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            const input = document.getElementById(btn.dataset.target);
            if (!input) return;
            const isPw = input.type === "password";
            input.type = isPw ? "text" : "password";
            btn.textContent = isPw ? "Hide" : "Show";
        });
    });

    const newPwInput = document.getElementById("new-password");
    const strengthFill = document.getElementById("pw-strength-fill");
    const strengthText = document.getElementById("pw-strength-text");
    if (newPwInput && strengthFill && strengthText) {
        newPwInput.addEventListener("input", () => {
            const val = newPwInput.value;
            let score = 0;
            if (val.length >= 6) score++;
            if (val.length >= 10) score++;
            if (/[A-Z]/.test(val) && /[0-9]/.test(val)) score++;
            if (/[^A-Za-z0-9]/.test(val)) score++;

            const widths = ["0%", "25%", "50%", "75%", "100%"];
            const colors = ["transparent", "#ef4444", "#f59e0b", "#3b82f6", "#22c55e"];
            const labels = ["", "Weak", "Fair", "Good", "Strong"];
            strengthFill.style.width = widths[score];
            strengthFill.style.background = colors[score];
            strengthText.textContent = labels[score];
        });
    }

    // Password Change Form
    const pwForm = document.getElementById("password-form");
    const savePwBtn = document.getElementById("save-pw-btn");
    if (pwForm) {
        pwForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            setLoading(savePwBtn, true, "Update Password");
            try {
                const res = await fetch("/api/settings/password", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        current_password: pwForm.current_password.value,
                        new_password: pwForm.new_password.value,
                        confirm_password: pwForm.confirm_password.value,
                    }),
                });
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || "Failed to update password.");
                pwForm.reset();
                if (strengthFill) strengthFill.style.width = "0%";
                if (strengthText) strengthText.textContent = "";
                showToast(data.message, "success");
            } catch (err) {
                showToast(err.message, "error");
            } finally {
                setLoading(savePwBtn, false, "Update Password");
            }
        });
    }

    // Save Preferences & Privacy Toggles
    async function savePreferences(payload, btn, defaultLabel) {
        if (btn) setLoading(btn, true, defaultLabel);
        try {
            const res = await fetch("/api/settings/preferences", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.error || "Failed to save settings.");
            showToast(data.message || "Settings saved.", "success");
        } catch (err) {
            showToast(err.message, "error");
        } finally {
            if (btn) setLoading(btn, false, defaultLabel);
        }
    }

    const savePrefsBtn = document.getElementById("save-prefs-btn");
    const themeSelect = document.getElementById("pref-theme");
    themeSelect?.addEventListener("change", () => {
        const val = themeSelect.value;
        localStorage.setItem("daypilot_theme", val);
        document.documentElement.setAttribute("data-theme", val);
    });

    const langSelect = document.getElementById("pref-language");
    langSelect?.addEventListener("change", () => {
        localStorage.setItem("daypilot_language", langSelect.value);
        location.reload();
    });

    if (savePrefsBtn) {
        savePrefsBtn.addEventListener("click", () => {
            const selectedTheme = document.getElementById("pref-theme").value;
            localStorage.setItem("daypilot_theme", selectedTheme);
            document.documentElement.setAttribute("data-theme", selectedTheme);
            savePreferences(
                {
                    theme: selectedTheme,
                    language: document.getElementById("pref-language").value,
                    email_notifications: document.getElementById("pref-email-notif").checked,
                    task_reminders: document.getElementById("pref-task-reminders").checked,
                    calendar_notifications: document.getElementById("pref-calendar-notif").checked,
                },
                savePrefsBtn,
                "Save Preferences"
            );
        });
    }

    const savePrivacyBtn = document.getElementById("save-privacy-btn");
    if (savePrivacyBtn) {
        savePrivacyBtn.addEventListener("click", () => {
            savePreferences(
                {
                    profile_visibility: document.getElementById("priv-visibility").value,
                    data_collection: document.getElementById("priv-data-collection").checked,
                },
                savePrivacyBtn,
                "Save Privacy Settings"
            );
        });
    }

    const secAlertToggle = document.getElementById("sec-alerts-toggle");
    if (secAlertToggle) {
        secAlertToggle.addEventListener("change", () => {
            savePreferences({ security_alerts: secAlertToggle.checked });
        });
    }

    // Clear Chat History
    const clearChatBtn = document.getElementById("clear-chat-btn");
    if (clearChatBtn) {
        clearChatBtn.addEventListener("click", async () => {
            if (!confirm("Are you sure you want to permanently clear all AI chat history?")) return;
            setLoading(clearChatBtn, true, "Clear Chat History");
            try {
                const res = await fetch("/api/settings/privacy/clear-chat", { method: "POST" });
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || "Failed to clear chat history.");
                showToast(data.message, "success");
            } catch (err) {
                showToast(err.message, "error");
            } finally {
                setLoading(clearChatBtn, false, "Clear Chat History");
            }
        });
    }

    // Delete Account
    const deleteAccountBtn = document.getElementById("delete-account-btn");
    if (deleteAccountBtn) {
        deleteAccountBtn.addEventListener("click", async () => {
            const confirmation = prompt("This action is permanent. Type DELETE to confirm account deletion:");
            if (confirmation !== "DELETE") return;
            try {
                const res = await fetch("/api/settings/privacy/delete-account", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ confirmation }),
                });
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || "Failed to delete account.");
                window.location.href = data.redirect || "/login";
            } catch (err) {
                showToast(err.message, "error");
            }
        });
    }

    // Logout confirmation
    const logoutBtn = document.getElementById("settings-logout-btn");
    if (logoutBtn) {
        logoutBtn.addEventListener("click", (e) => {
            if (!confirm("Are you sure you want to log out?")) {
                e.preventDefault();
            }
        });
    }
});
