document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-preview-step]");
  if (!btn) return;
  const step = btn.getAttribute("data-preview-step");
  if (!step) return;
  const url = new URL(window.location.href);
  url.searchParams.set("step", step);
  window.location.href = url.toString();
});

(function () {
  const form = document.querySelector("[data-builder-form]");
  if (!form) return;
  const preview = form.querySelector("[data-miniapp-preview]");
  const miniPane = form.querySelector('[data-preview-pane="miniapp"]');
  const textPane = form.querySelector('[data-preview-pane="text"]');
  const channelInput = form.querySelector('input[name="preview_channel"]');
  const hint = form.querySelector("[data-preview-hint]");
  const menuLabel = form.querySelector("[data-menu-label]");
  let saveTimer = 0;

  function themeVarsFrom(input) {
    return {
      "--theme-accent": input.dataset.themeAccent,
      "--theme-accent-hover": input.dataset.themeAccentHover,
      "--theme-accent-ink": input.dataset.themeAccentInk,
      "--theme-bg": input.dataset.themeBg,
      "--theme-card": input.dataset.themeCard,
      "--theme-ink": input.dataset.themeInk,
      "--theme-muted": input.dataset.themeMuted,
    };
  }

  function paintThemeTarget(el, vars) {
    if (!el) return;
    Object.entries(vars).forEach(([key, value]) => {
      if (!value) return;
      el.style.setProperty(key, value);
    });
    el.style.setProperty("--accent", vars["--theme-accent"]);
    el.style.setProperty("--accent-hover", vars["--theme-accent-hover"] || vars["--theme-accent"]);
    el.style.setProperty("--accent-ink", vars["--theme-accent-ink"]);
    el.style.setProperty("--card", vars["--theme-card"]);
    el.style.setProperty("--ink", vars["--theme-ink"]);
    el.style.setProperty("--muted", vars["--theme-muted"]);
    el.style.setProperty("--bg", vars["--theme-bg"]);
  }

  function applyTheme(vars) {
    if (!vars) return;
    paintThemeTarget(preview, vars);
    paintThemeTarget(miniPane, vars);
    if (preview) {
      preview.style.background = vars["--theme-bg"];
      preview.style.color = vars["--theme-ink"];
    }
  }

  function applyLayout(id) {
    if (!preview || !id) return;
    preview.classList.remove("ma-layout-grid", "ma-layout-list", "ma-layout-menu", "ma-layout-tiles");
    preview.classList.add("ma-layout-" + id);
    if (miniPane) {
      miniPane.classList.remove("ma-layout-grid", "ma-layout-list", "ma-layout-menu", "ma-layout-tiles");
      miniPane.classList.add("ma-layout-" + id);
    }
    if (menuLabel) menuLabel.hidden = id !== "menu";
  }

  function showStorefront() {
    if (miniPane) miniPane.hidden = false;
    if (textPane) textPane.hidden = true;
    if (channelInput) channelInput.value = "miniapp";
    if (hint) hint.textContent = "Mini App · вітрина";
    const url = new URL(window.location.href);
    url.searchParams.set("channel", "miniapp");
    window.history.replaceState({}, "", url);
  }

  function persistAppearance() {
    clearTimeout(saveTimer);
    saveTimer = window.setTimeout(() => {
      const data = new FormData(form);
      data.set("preview_channel", "miniapp");
      fetch(form.action || "/app/bot-builder", {
        method: "POST",
        body: data,
        redirect: "manual",
        credentials: "same-origin",
        headers: { "X-Requested-With": "fetch" },
      }).catch(() => {});
    }, 120);
  }

  function onThemePick(input) {
    if (!input) return;
    showStorefront();
    applyTheme(themeVarsFrom(input));
    persistAppearance();
  }

  function onLayoutPick(input) {
    if (!input) return;
    showStorefront();
    applyLayout(input.value);
    persistAppearance();
  }

  form.addEventListener("change", (e) => {
    const t = e.target;
    if (!(t instanceof HTMLInputElement)) return;
    if (t.name === "theme_id") onThemePick(t);
    if (t.name === "layout_id") onLayoutPick(t);
  });

  form.addEventListener("click", (e) => {
    const pick = e.target.closest(".theme-pick, .layout-pick");
    if (!pick || !form.contains(pick)) return;
    const input = pick.querySelector('input[type="radio"]');
    if (!input) return;
    if (!input.checked) input.checked = true;
    if (input.name === "theme_id") onThemePick(input);
    if (input.name === "layout_id") onLayoutPick(input);
  });
})();
