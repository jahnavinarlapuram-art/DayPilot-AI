/**
 * DayPilot — Reusable Interaction & Motion Library
 *
 * Implements 18 intentional UI interaction patterns powered by GSAP 3 (with a
 * graceful vanilla fallback if GSAP is unavailable) and full reduced-motion
 * accessibility support.
 */

(function (global) {
    "use strict";

    const hasGSAP = () => typeof global.gsap !== "undefined";

    const prefersReducedMotion = () =>
        window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
        document.documentElement.classList.contains("reduce-motion");

    /* ----------------------------------------------------------------------
       1. Dark Mode Wipe (Liquid Ink-Drop Transition)
       ---------------------------------------------------------------------- */
    function spawnInkRing(x, y, nextTheme) {
        const ring = document.createElement("div");
        ring.style.cssText = `
            position: fixed;
            left: ${x}px;
            top: ${y}px;
            width: 24px;
            height: 24px;
            margin-left: -12px;
            margin-top: -12px;
            border-radius: 50%;
            border: 2px solid ${nextTheme === "dark" ? "rgba(10, 132, 255, 0.55)" : "rgba(0, 122, 255, 0.45)"};
            pointer-events: none;
            z-index: 10000;
        `;
        document.body.appendChild(ring);
        if (hasGSAP()) {
            global.gsap.fromTo(
                ring,
                { scale: 0.6, opacity: 0.9 },
                {
                    scale: 5.5,
                    opacity: 0,
                    duration: 0.55,
                    ease: "power2.out",
                    onComplete: () => ring.remove(),
                }
            );
        } else {
            ring.remove();
        }
    }

    function themeWipe(nextTheme, triggerEl, applyThemeFn) {
        const currentTheme = document.documentElement.getAttribute("data-theme") || "light";
        if (currentTheme === nextTheme) return;

        if (prefersReducedMotion()) {
            applyThemeFn(nextTheme);
            return;
        }

        const rect = triggerEl
            ? triggerEl.getBoundingClientRect()
            : { left: window.innerWidth - 40, top: 24, width: 24, height: 24 };
        const x = rect.left + rect.width / 2;
        const y = rect.top + rect.height / 2;
        const endRadius = Math.hypot(
            Math.max(x, window.innerWidth - x),
            Math.max(y, window.innerHeight - y)
        ) * 1.05;

        spawnInkRing(x, y, nextTheme);

        if (triggerEl && hasGSAP()) {
            global.gsap.fromTo(
                triggerEl,
                { rotate: -25, scale: 0.88 },
                { rotate: 0, scale: 1, duration: 0.45, ease: "back.out(2)" }
            );
        }

        // Liquid ink-drop overlay (works reliably across all browsers & webviews)
        const overlay = document.createElement("div");
        overlay.className = "theme-wipe-overlay";
        overlay.style.backgroundColor = nextTheme === "dark" ? "#09090b" : "#f5f5f7";
        overlay.style.clipPath = `circle(0px at ${x}px ${y}px)`;
        document.body.appendChild(overlay);

        if (hasGSAP()) {
            global.gsap.to(overlay, {
                clipPath: `circle(${endRadius}px at ${x}px ${y}px)`,
                duration: 0.55,
                ease: "expo.inOut",
                onComplete: () => {
                    applyThemeFn(nextTheme);
                    global.gsap.to(overlay, {
                        opacity: 0,
                        duration: 0.16,
                        onComplete: () => overlay.remove(),
                    });
                },
            });
        } else {
            applyThemeFn(nextTheme);
            overlay.remove();
        }
    }

    /* ----------------------------------------------------------------------
       2. Number Odometer
       ---------------------------------------------------------------------- */
    function animateOdometer(el, targetValue, suffix = "") {
        if (!el) return;
        const target = Number(targetValue);
        if (Number.isNaN(target)) {
            el.textContent = `${targetValue}${suffix}`;
            return;
        }
        const current = Number(el.dataset.odometerCurrent ?? 0);
        el.dataset.odometerCurrent = String(target);

        if (prefersReducedMotion()) {
            el.textContent = `${Math.round(target)}${suffix}`;
            return;
        }

        const state = { val: current };
        if (hasGSAP()) {
            global.gsap.to(state, {
                val: target,
                duration: 0.65,
                ease: "power2.out",
                onUpdate: () => {
                    el.textContent = `${Math.round(state.val)}${suffix}`;
                },
            });
        } else {
            el.textContent = `${Math.round(target)}${suffix}`;
        }
    }

    function initOdometers(root = document) {
        root.querySelectorAll("[data-odometer]").forEach((el) => {
            const val = el.getAttribute("data-odometer");
            const suffix = el.getAttribute("data-odometer-suffix") || "";
            animateOdometer(el, val, suffix);
        });
    }

    /* ----------------------------------------------------------------------
       3. Text Decode (Precision Reveal for AI Highlights)
       ---------------------------------------------------------------------- */
    function textDecode(el, finalText, durationMs = 420) {
        if (!el) return;
        const target = finalText ?? el.textContent ?? "";
        if (prefersReducedMotion() || target.length > 260) {
            el.textContent = target;
            return;
        }

        const glyphs = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";
        const start = performance.now();
        el.classList.add("text-decode-active");

        function frame(now) {
            const progress = Math.min(1, (now - start) / durationMs);
            const settledCount = Math.floor(progress * target.length);
            let output = "";
            for (let i = 0; i < target.length; i++) {
                const ch = target[i];
                if (i < settledCount || ch === " " || ch === "\n") {
                    output += ch;
                } else {
                    output += glyphs[Math.floor(Math.random() * glyphs.length)];
                }
            }
            el.textContent = output;
            if (progress < 1) {
                requestAnimationFrame(frame);
            } else {
                el.textContent = target;
                el.classList.remove("text-decode-active");
            }
        }
        requestAnimationFrame(frame);
    }

    /* ----------------------------------------------------------------------
       4. Checkmark Draw
       ---------------------------------------------------------------------- */
    function triggerCheckDraw(buttonEl, checked) {
        if (!buttonEl) return;
        buttonEl.classList.toggle("is-checked", Boolean(checked));
        buttonEl.setAttribute("aria-pressed", String(Boolean(checked)));
        if (checked && !prefersReducedMotion() && hasGSAP()) {
            global.gsap.fromTo(
                buttonEl,
                { scale: 0.84 },
                { scale: 1, duration: 0.28, ease: "back.out(2.2)" }
            );
        }
    }

    /* ----------------------------------------------------------------------
       5. Skeleton Handoff
       ---------------------------------------------------------------------- */
    function skeletonHandoff(container, renderFn) {
        if (!container) return;
        const runRender = () => {
            renderFn();
            if (!prefersReducedMotion() && hasGSAP() && container.children.length > 0) {
                global.gsap.from(container.children, {
                    opacity: 0,
                    y: 8,
                    duration: 0.28,
                    stagger: 0.035,
                    ease: "power2.out",
                    clearProps: "transform,opacity",
                });
            }
        };
        if (prefersReducedMotion() || !hasGSAP()) {
            runRender();
            return;
        }
        global.gsap.to(container, {
            opacity: 0.3,
            duration: 0.12,
            onComplete: () => {
                container.style.opacity = "1";
                runRender();
            },
        });
    }

    /* ----------------------------------------------------------------------
       6. Carousel Depth
       ---------------------------------------------------------------------- */
    function initDepthCarousel(root) {
        if (!root) return;
        const cards = Array.from(root.querySelectorAll(".depth-card"));
        if (cards.length === 0) return;

        let activeIndex = 0;
        const prevBtn = root.querySelector("[data-carousel-prev]");
        const nextBtn = root.querySelector("[data-carousel-next]");
        const indicator = root.querySelector("[data-carousel-indicator]");

        function sync() {
            cards.forEach((card, idx) => {
                const diff = (idx - activeIndex + cards.length) % cards.length;
                if (diff === 0) card.setAttribute("data-depth", "0");
                else if (diff === 1) card.setAttribute("data-depth", "1");
                else if (diff === 2) card.setAttribute("data-depth", "2");
                else card.setAttribute("data-depth", "hidden");
            });
            if (indicator) {
                indicator.textContent = `${activeIndex + 1} / ${cards.length}`;
            }
        }

        prevBtn?.addEventListener("click", () => {
            activeIndex = (activeIndex - 1 + cards.length) % cards.length;
            sync();
        });
        nextBtn?.addEventListener("click", () => {
            activeIndex = (activeIndex + 1) % cards.length;
            sync();
        });

        sync();
    }

    /* ----------------------------------------------------------------------
       7. Delete Collapse
       ---------------------------------------------------------------------- */
    function deleteCollapse(el, onComplete) {
        if (!el) {
            onComplete?.();
            return;
        }
        if (prefersReducedMotion() || !hasGSAP()) {
            el.remove();
            onComplete?.();
            return;
        }
        el.classList.add("is-collapsing");
        const height = el.getBoundingClientRect().height;
        global.gsap.fromTo(
            el,
            { height, opacity: 1 },
            {
                height: 0,
                opacity: 0,
                marginTop: 0,
                marginBottom: 0,
                paddingTop: 0,
                paddingBottom: 0,
                duration: 0.24,
                ease: "power2.inOut",
                onComplete: () => {
                    el.remove();
                    onComplete?.();
                },
            }
        );
    }

    /* ----------------------------------------------------------------------
       10. Toast Stack
       ---------------------------------------------------------------------- */
    function ensureToastStack() {
        let stack = document.getElementById("daypilot-toast-stack");
        if (!stack) {
            stack = document.createElement("div");
            stack.id = "daypilot-toast-stack";
            stack.className = "toast-stack";
            stack.setAttribute("aria-live", "polite");
            document.body.appendChild(stack);
        }
        return stack;
    }

    function showToast(message, type = "info", durationMs = 3600) {
        const stack = ensureToastStack();
        const item = document.createElement("div");
        item.className = `toast-item toast-${type}`;

        const textSpan = document.createElement("span");
        textSpan.textContent = message;

        const dismissBtn = document.createElement("button");
        dismissBtn.type = "button";
        dismissBtn.className = "toast-dismiss";
        dismissBtn.setAttribute("aria-label", "Dismiss notification");
        dismissBtn.textContent = "✕";

        const close = () => {
            if (prefersReducedMotion() || !hasGSAP()) {
                item.remove();
                return;
            }
            global.gsap.to(item, {
                opacity: 0,
                y: 8,
                scale: 0.96,
                duration: 0.18,
                onComplete: () => item.remove(),
            });
        };

        dismissBtn.addEventListener("click", close);
        item.appendChild(textSpan);
        item.appendChild(dismissBtn);
        stack.appendChild(item);

        // Keep stack tidy (max 4 visible)
        while (stack.children.length > 4) {
            stack.firstElementChild?.remove();
        }

        if (!prefersReducedMotion() && hasGSAP()) {
            global.gsap.from(item, {
                opacity: 0,
                y: 14,
                scale: 0.95,
                duration: 0.26,
                ease: "back.out(1.6)",
            });
        }

        if (durationMs > 0) {
            setTimeout(() => {
                if (item.isConnected) close();
            }, durationMs);
        }
    }

    /* ----------------------------------------------------------------------
       11. Swipe Actions (Touch / Pointer Swipe on Task Rows)
       ---------------------------------------------------------------------- */
    function attachSwipeAction(container, foregroundEl, backdropEl, { onSwipeRight, onSwipeLeft }) {
        if (!container || !foregroundEl || !backdropEl) return;
        let startX = 0;
        let currentX = 0;
        let tracking = false;

        foregroundEl.addEventListener("pointerdown", (e) => {
            if (e.pointerType === "mouse" && e.button !== 0) return;
            if (e.target.closest("button, select, input, a")) return;
            startX = e.clientX;
            currentX = 0;
            tracking = true;
        });

        foregroundEl.addEventListener("pointermove", (e) => {
            if (!tracking) return;
            const dx = e.clientX - startX;
            if (Math.abs(dx) < 10) return;
            currentX = Math.max(-96, Math.min(96, dx));
            foregroundEl.style.transform = `translateX(${currentX}px)`;
            backdropEl.classList.toggle("swipe-right", currentX > 24);
            backdropEl.classList.toggle("swipe-left", currentX < -24);
            backdropEl.textContent = currentX > 24 ? "Complete" : currentX < -24 ? "Delete" : "";
        });

        const endSwipe = () => {
            if (!tracking) return;
            tracking = false;
            if (currentX >= 68) {
                onSwipeRight?.();
            } else if (currentX <= -68) {
                onSwipeLeft?.();
            }
            foregroundEl.style.transition = "transform 220ms cubic-bezier(0.22, 1, 0.36, 1)";
            foregroundEl.style.transform = "translateX(0px)";
            setTimeout(() => {
                foregroundEl.style.transition = "";
                backdropEl.classList.remove("swipe-right", "swipe-left");
                backdropEl.textContent = "";
            }, 220);
        };

        foregroundEl.addEventListener("pointerup", endSwipe);
        foregroundEl.addEventListener("pointercancel", endSwipe);
    }

    /* ----------------------------------------------------------------------
       12. Toggle Squash
       ---------------------------------------------------------------------- */
    function initSquashToggles(root = document) {
        root.querySelectorAll(".squash-switch").forEach((btn) => {
            if (btn.dataset.bound === "1") return;
            btn.dataset.bound = "1";
            btn.addEventListener("click", () => {
                const isChecked = btn.getAttribute("aria-checked") === "true";
                const next = !isChecked;
                btn.setAttribute("aria-checked", String(next));
                btn.dispatchEvent(new CustomEvent("squash:change", { detail: { checked: next } }));
            });
        });
    }

    /* ----------------------------------------------------------------------
       13. Hold to Confirm
       ---------------------------------------------------------------------- */
    function attachHoldToConfirm(buttonEl, { holdMs = 800, onConfirm }) {
        if (!buttonEl || buttonEl.dataset.holdBound === "1") return;
        buttonEl.dataset.holdBound = "1";
        buttonEl.classList.add("hold-confirm-btn");

        const labelText = buttonEl.textContent.trim();
        buttonEl.textContent = "";

        const fill = document.createElement("span");
        fill.className = "hold-confirm-fill";

        const label = document.createElement("span");
        label.className = "hold-confirm-label";
        label.textContent = labelText;

        buttonEl.appendChild(fill);
        buttonEl.appendChild(label);

        let timer = null;
        let tween = null;
        let confirmed = false;

        const reset = () => {
            clearTimeout(timer);
            timer = null;
            if (tween) {
                tween.kill();
                tween = null;
            }
            if (hasGSAP()) {
                global.gsap.to(fill, { scaleX: 0, duration: 0.15 });
            } else {
                fill.style.transform = "scaleX(0)";
            }
            if (!confirmed) {
                label.textContent = labelText;
            }
        };

        const startHold = (e) => {
            if (buttonEl.disabled) return;
            if (e.type === "pointerdown" && e.button !== 0) return;
            confirmed = false;
            label.textContent = "Keep holding...";
            if (hasGSAP() && !prefersReducedMotion()) {
                tween = global.gsap.fromTo(
                    fill,
                    { scaleX: 0 },
                    { scaleX: 1, duration: holdMs / 1000, ease: "none" }
                );
            } else {
                fill.style.transform = "scaleX(1)";
            }
            timer = setTimeout(() => {
                confirmed = true;
                label.textContent = labelText;
                reset();
                onConfirm?.();
            }, holdMs);
        };

        buttonEl.addEventListener("pointerdown", startHold);
        buttonEl.addEventListener("pointerup", reset);
        buttonEl.addEventListener("pointerleave", reset);
        buttonEl.addEventListener("pointercancel", reset);
        buttonEl.addEventListener("keydown", (e) => {
            if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                if (!timer) startHold(e);
            }
        });
        buttonEl.addEventListener("keyup", (e) => {
            if (e.key === "Enter" || e.key === " ") reset();
        });
    }

    /* ----------------------------------------------------------------------
       15. Button to Progress
       ---------------------------------------------------------------------- */
    function setButtonProgress(btn, loading, loadingLabel = "Working...") {
        if (!btn) return;
        if (loading) {
            if (!btn.dataset.origHtml) {
                btn.dataset.origHtml = btn.innerHTML;
            }
            btn.classList.add("is-loading");
            btn.disabled = true;
            btn.innerHTML = `<span class="btn-spinner" aria-hidden="true"></span><span>${loadingLabel}</span>`;
        } else {
            btn.classList.remove("is-loading");
            btn.disabled = false;
            if (btn.dataset.origHtml) {
                btn.innerHTML = btn.dataset.origHtml;
                delete btn.dataset.origHtml;
            }
        }
    }

    /* ----------------------------------------------------------------------
       16. Origin Aware Menu
       ---------------------------------------------------------------------- */
    let activeMenuCleanup = null;

    function openOriginMenu(triggerEl, items) {
        if (activeMenuCleanup) {
            activeMenuCleanup();
        }
        const layer = document.createElement("div");
        layer.className = "origin-menu-layer open";

        const menu = document.createElement("div");
        menu.className = "origin-menu";
        menu.setAttribute("role", "menu");

        items.forEach((item) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = `origin-menu-item${item.danger ? " danger" : ""}`;
            btn.setAttribute("role", "menuitem");
            btn.textContent = item.label;
            btn.addEventListener("click", () => {
                close();
                item.onSelect?.();
            });
            menu.appendChild(btn);
        });

        layer.appendChild(menu);
        document.body.appendChild(layer);

        const triggerRect = triggerEl.getBoundingClientRect();
        const menuRect = menu.getBoundingClientRect();

        const openLeft = triggerRect.right - menuRect.width < 12;
        const openUp = triggerRect.bottom + menuRect.height + 12 > window.innerHeight;

        const left = openLeft
            ? Math.max(12, triggerRect.left)
            : Math.min(window.innerWidth - menuRect.width - 12, triggerRect.right - menuRect.width);
        const top = openUp
            ? Math.max(12, triggerRect.top - menuRect.height - 6)
            : triggerRect.bottom + 6;

        const originX = openLeft ? "left" : "right";
        const originY = openUp ? "bottom" : "top";
        menu.style.left = `${left}px`;
        menu.style.top = `${top}px`;
        menu.style.transformOrigin = `${originX} ${originY}`;

        if (!prefersReducedMotion() && hasGSAP()) {
            global.gsap.fromTo(
                menu,
                { opacity: 0, scale: 0.86 },
                { opacity: 1, scale: 1, duration: 0.18, ease: "back.out(1.7)" }
            );
        } else {
            menu.style.opacity = "1";
            menu.style.transform = "scale(1)";
        }

        function close() {
            document.removeEventListener("keydown", onKey);
            layer.remove();
            activeMenuCleanup = null;
        }

        function onKey(e) {
            if (e.key === "Escape") close();
        }

        layer.addEventListener("click", (e) => {
            if (e.target === layer) close();
        });
        document.addEventListener("keydown", onKey);
        activeMenuCleanup = close;
    }

    /* ----------------------------------------------------------------------
       17. Search Expand
       ---------------------------------------------------------------------- */
    function initSearchExpand(container, onInput) {
        if (!container) return;
        const btn = container.querySelector(".search-expand-btn");
        const input = container.querySelector(".search-expand-input");
        if (!btn || !input) return;

        const open = () => {
            container.classList.add("expanded");
            input.focus();
        };
        const closeIfEmpty = () => {
            if (!input.value.trim()) {
                container.classList.remove("expanded");
            }
        };

        btn.addEventListener("click", () => {
            if (container.classList.contains("expanded")) {
                if (input.value) {
                    input.value = "";
                    onInput?.("");
                }
                input.focus();
            } else {
                open();
            }
        });

        input.addEventListener("input", () => onInput?.(input.value));
        input.addEventListener("blur", closeIfEmpty);
        input.addEventListener("keydown", (e) => {
            if (e.key === "Escape") {
                input.value = "";
                onInput?.("");
                container.classList.remove("expanded");
                input.blur();
            }
        });
    }

    /* ----------------------------------------------------------------------
       18. Velocity Tilt
       ---------------------------------------------------------------------- */
    function initVelocityTilt(root = document) {
        if (prefersReducedMotion() || !hasGSAP()) return;
        root.querySelectorAll(".velocity-tilt-card").forEach((card) => {
            if (card.dataset.tiltBound === "1") return;
            card.dataset.tiltBound = "1";
            let lastX = 0;
            let lastTime = performance.now();

            card.addEventListener("pointermove", (e) => {
                const now = performance.now();
                const dt = Math.max(12, now - lastTime);
                const vx = (e.clientX - lastX) / dt;
                lastX = e.clientX;
                lastTime = now;

                const tiltY = Math.max(-3.5, Math.min(3.5, vx * 2.2));
                const rect = card.getBoundingClientRect();
                const relY = (e.clientY - rect.top) / rect.height - 0.5;
                const tiltX = -relY * 3;

                global.gsap.to(card, {
                    rotateY: tiltY,
                    rotateX: tiltX,
                    duration: 0.25,
                    ease: "power2.out",
                    transformPerspective: 900,
                });
            });

            card.addEventListener("pointerleave", () => {
                global.gsap.to(card, {
                    rotateY: 0,
                    rotateX: 0,
                    duration: 0.4,
                    ease: "power3.out",
                });
            });
        });
    }

    global.DayPilotUI = {
        themeWipe,
        animateOdometer,
        initOdometers,
        textDecode,
        triggerCheckDraw,
        skeletonHandoff,
        initDepthCarousel,
        deleteCollapse,
        showToast,
        attachSwipeAction,
        initSquashToggles,
        attachHoldToConfirm,
        setButtonProgress,
        openOriginMenu,
        initSearchExpand,
        initVelocityTilt,
        prefersReducedMotion,
    };
})(window);
