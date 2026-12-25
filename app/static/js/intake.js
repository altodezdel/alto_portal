document.addEventListener("DOMContentLoaded", () => {
  // --- Brand-specific intake field toggle (New Request) ---
  const serviceSelect = document.getElementById("service_id");
  const altoFields = document.getElementById("alto-fields");
  const algraphicsFields = document.getElementById("algraphics-fields");

  function enableInputs(container, enabled) {
    if (!container) return;
    container.querySelectorAll("input, select, textarea").forEach((el) => {
      el.disabled = !enabled;
    });
  }

  function toggleBrandFields() {
    if (!serviceSelect || !altoFields || !algraphicsFields) return;
    const selected = serviceSelect.options
      ? serviceSelect.options[serviceSelect.selectedIndex]
      : null;
    const brand = (selected || serviceSelect).getAttribute("data-brand") || "";

    if (brand === "ALGRAPHICS") {
      algraphicsFields.style.display = "block";
      altoFields.style.display = "none";
      enableInputs(algraphicsFields, true);
      enableInputs(altoFields, false);
    } else {
      altoFields.style.display = "block";
      algraphicsFields.style.display = "none";
      enableInputs(altoFields, true);
      enableInputs(algraphicsFields, false);
    }
  }

  if (serviceSelect && altoFields && algraphicsFields) {
    serviceSelect.addEventListener("change", toggleBrandFields);
    toggleBrandFields();
  }

  // --- Theme (dual: light/dark) ---
  const root = document.documentElement;
  const i18n = {
    light: root.dataset.i18nLight || "Light mode",
    dark: root.dataset.i18nDark || "Dark mode",
    switchLight: root.dataset.i18nSwitchLight || "Switch to light mode",
    switchDark: root.dataset.i18nSwitchDark || "Switch to dark mode",
    collapse: root.dataset.i18nCollapse || "Collapse sidebar",
    expand: root.dataset.i18nExpand || "Expand sidebar",
    confirm: root.dataset.i18nConfirm || "Confirm action",
    del: root.dataset.i18nDelete || "Delete",
    pleaseWait: root.dataset.i18nPleaseWait || "Please wait...",
  };
  const themeToggles = document.querySelectorAll("[data-theme-toggle]");

  function getPreferredTheme() {
    try {
      const stored = localStorage.getItem("alto-theme");
      if (stored === "light" || stored === "dark") return stored;
    } catch (e) {}
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  }

  function applyTheme(theme, persist) {
    const next = theme === "light" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    themeToggles.forEach((btn) => {
      btn.setAttribute("aria-pressed", String(next === "dark"));
      const label = next === "dark" ? i18n.switchLight : i18n.switchDark;
      btn.setAttribute("aria-label", label);
      btn.setAttribute("title", label);
      const text = btn.querySelector("[data-theme-toggle-text]");
      if (text) text.textContent = next === "dark" ? i18n.light : i18n.dark;
      const icon = btn.querySelector("[data-theme-toggle-icon]");
      if (icon) icon.innerHTML = next === "dark"
        ? "<circle cx='12' cy='12' r='4'></circle><path d='M12 2v2.5M12 19.5V22M4.22 4.22l1.77 1.77M17.01 17.01l1.77 1.77M2 12h2.5M19.5 12H22M4.22 19.78l1.77-1.77M17.01 6.99l1.77-1.77'></path>"
        : "<path d='M21 12.79A9 9 0 1 1 11.21 3c.2 0 .4 0 .6.02A7 7 0 0 0 21 12.17c0 .21.01.41 0 .62z'></path>";
    });
    if (persist) {
      try { localStorage.setItem("alto-theme", next); } catch (e) {}
    }
  }

  applyTheme(root.getAttribute("data-theme") || getPreferredTheme(), false);
  themeToggles.forEach((btn) => {
    btn.addEventListener("click", () => {
      const current = root.getAttribute("data-theme") || "dark";
      applyTheme(current === "dark" ? "light" : "dark", true);
    });
  });

  // --- Sidebar (collapsible dashboard) ---
  const shell = document.querySelector("[data-app-shell]");
  const sidebar = document.getElementById("app-sidebar");
  const sidebarToggles = document.querySelectorAll("[data-sidebar-toggle]");
  const sidebarOverlay = document.querySelector("[data-sidebar-overlay]");
  const mobileMq = window.matchMedia("(max-width: 979px)");

  function isMobile() { return mobileMq.matches; }

  function getCollapsedPref() {
    try { return localStorage.getItem("alto-sidebar-collapsed") === "true"; } catch (e) { return false; }
  }

  function applySidebarState() {
    if (!shell) return;
    const collapsed = getCollapsedPref();
    shell.classList.toggle("is-collapsed", collapsed && !isMobile());
    sidebarToggles.forEach((btn) => {
      if (btn.hasAttribute("data-sidebar-collapse")) {
        btn.setAttribute("aria-expanded", String(!collapsed));
        const label = collapsed ? i18n.expand : i18n.collapse;
        btn.setAttribute("aria-label", label);
        btn.setAttribute("title", label);
        const text = btn.querySelector("[data-sidebar-toggle-text]");
        if (text) text.textContent = label;
      }
    });
  }

  function openMobileSidebar() {
    if (!shell || !sidebar) return;
    shell.classList.add("sidebar-mobile-open");
    sidebarToggles.forEach((btn) => {
      if (btn.hasAttribute("data-sidebar-mobile")) btn.setAttribute("aria-expanded", "true");
    });
  }
  function closeMobileSidebar() {
    if (!shell) return;
    shell.classList.remove("sidebar-mobile-open");
    sidebarToggles.forEach((btn) => {
      if (btn.hasAttribute("data-sidebar-mobile")) btn.setAttribute("aria-expanded", "false");
    });
  }

  if (shell && sidebar) {
    applySidebarState();

    sidebarToggles.forEach((btn) => {
      btn.addEventListener("click", () => {
        if (btn.hasAttribute("data-sidebar-mobile")) {
          shell.classList.contains("sidebar-mobile-open") ? closeMobileSidebar() : openMobileSidebar();
          return;
        }
        // desktop collapse toggle
        const next = !getCollapsedPref();
        try { localStorage.setItem("alto-sidebar-collapsed", String(next)); } catch (e) {}
        applySidebarState();
      });
    });

    if (sidebarOverlay) sidebarOverlay.addEventListener("click", closeMobileSidebar);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeMobileSidebar();
    });

    // Close mobile drawer when navigating
    sidebar.querySelectorAll("a.nav-link").forEach((a) => {
      a.addEventListener("click", () => { if (isMobile()) closeMobileSidebar(); });
    });

    const onMqChange = () => {
      closeMobileSidebar();
      applySidebarState();
    };
    if (mobileMq.addEventListener) mobileMq.addEventListener("change", onMqChange);
    else if (mobileMq.addListener) mobileMq.addListener(onMqChange);
  }

  // --- Confirmation modal (delete / destructive actions) ---
  const confirmModal = document.getElementById("confirm-modal");
  const confirmForm = document.getElementById("confirm-modal-form");
  const confirmTitle = document.getElementById("confirm-modal-title");
  const confirmMessage = document.getElementById("confirm-modal-message");
  const confirmSubmit = document.getElementById("confirm-modal-submit");
  let lastFocused = null;

  function openConfirmModal(trigger) {
    if (!confirmModal || !confirmForm) return;
    lastFocused = document.activeElement;
    confirmForm.action = trigger.getAttribute("data-action") || "";
    confirmTitle.textContent = trigger.getAttribute("data-title") || i18n.confirm;
    confirmMessage.textContent = trigger.getAttribute("data-message") || "";
    confirmSubmit.textContent = trigger.getAttribute("data-confirm-label") || i18n.del;
    confirmModal.hidden = false;
    confirmModal.setAttribute("aria-hidden", "false");
    document.body.style.overflow = "hidden";
    if (confirmSubmit) confirmSubmit.focus();
  }

  function closeConfirmModal() {
    if (!confirmModal) return;
    confirmModal.hidden = true;
    confirmModal.setAttribute("aria-hidden", "true");
    document.body.style.overflow = "";
    if (lastFocused && typeof lastFocused.focus === "function") lastFocused.focus();
  }

  if (confirmModal && confirmForm) {
    document.addEventListener("click", (e) => {
      const trigger = e.target.closest("[data-confirm-delete]");
      if (trigger) {
        e.preventDefault();
        openConfirmModal(trigger);
        return;
      }
      if (e.target.closest("[data-confirm-close]") || e.target === confirmModal) {
        closeConfirmModal();
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !confirmModal.hidden) closeConfirmModal();
    });
  }

  // --- Notifications dropdown ---
  const notifToggle = document.querySelector("[data-notif-toggle]");
  const notifPanel = document.getElementById("notifications-panel");

  function closeNotifPanel() {
    if (!notifPanel || notifPanel.hidden) return;
    notifPanel.hidden = true;
    if (notifToggle) notifToggle.setAttribute("aria-expanded", "false");
  }

  if (notifToggle && notifPanel) {
    notifToggle.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = notifPanel.hidden;
      notifPanel.hidden = !willOpen;
      notifToggle.setAttribute("aria-expanded", String(willOpen));
    });
    document.addEventListener("click", (e) => {
      if (!e.target.closest(".notif-wrap")) closeNotifPanel();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeNotifPanel();
    });
  }

  // --- Flash dismiss ---
  document.querySelectorAll("[data-flash-close]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const flash = btn.closest(".flash");
      if (flash) flash.remove();
    });
  });

  // --- Submit/loading state (prevents double submit, preserves form submit) ---
  document.querySelectorAll("form").forEach((form) => {
    form.addEventListener("submit", () => {
      if (form.dataset.submitting === "true") return;
      form.dataset.submitting = "true";
      const buttons = form.querySelectorAll('button[type="submit"], button:not([type])');
      buttons.forEach((btn) => {
        btn.dataset.originalText = btn.textContent;
        btn.setAttribute("aria-busy", "true");
        btn.disabled = true;
        btn.textContent = i18n.pleaseWait;
      });
      // Safety reset in case navigation is cancelled/blocked
      window.setTimeout(() => {
        form.dataset.submitting = "false";
        buttons.forEach((btn) => {
          btn.disabled = false;
          btn.removeAttribute("aria-busy");
          if (btn.dataset.originalText) btn.textContent = btn.dataset.originalText;
        });
      }, 6000);
    });
  });
});
