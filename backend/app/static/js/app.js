document.addEventListener("click", (e) => {
  // UA/EN switch: the cookie drives server pages, localStorage the React cabinet.
  const langBtn = e.target.closest("[data-set-lang]");
  if (langBtn) {
    const lang = langBtn.getAttribute("data-set-lang") === "en" ? "en" : "uk";
    document.cookie = "openslot_lang=" + lang + "; path=/; max-age=31536000; samesite=lax";
    try { localStorage.setItem("openslot-lang", lang); } catch (_) {}
    window.location.reload();
    return;
  }
  // Mobile cabinet menu: the sidebar collapses to a header bar under 900px.
  const menuToggle = e.target.closest("[data-app-menu-toggle]");
  if (menuToggle) {
    const sidebar = menuToggle.closest("[data-app-sidebar]");
    const open = sidebar ? sidebar.classList.toggle("is-open") : false;
    menuToggle.setAttribute("aria-expanded", open ? "true" : "false");
    return;
  }
  const toggle = e.target.closest("[data-theme-toggle]");
  if (toggle) {
    const root = document.documentElement;
    const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    try { localStorage.setItem("openslot-theme", next); } catch (_) {}
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", next === "dark" ? "#1a1714" : "#0f6b5c");
    toggle.setAttribute("aria-pressed", next === "dark" ? "true" : "false");
    return;
  }
  const btn = e.target.closest("[data-copy]");
  if (!btn) return;
  const sel = btn.getAttribute("data-copy");
  const el = sel ? document.querySelector(sel) : null;
  const text = el ? (el.value || el.textContent || "") : btn.getAttribute("data-copy-text") || "";
  if (!text) return;
  const original = btn.textContent;
  const done = () => {
    btn.textContent = "Скопійовано";
    setTimeout(() => { btn.textContent = original; }, 1500);
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text.trim()).then(done).catch(() => {
      fallbackCopy(text.trim());
      done();
    });
  } else {
    fallbackCopy(text.trim());
    done();
  }
});

function fallbackCopy(text) {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "absolute";
  ta.style.left = "-9999px";
  document.body.appendChild(ta);
  ta.select();
  try { document.execCommand("copy"); } catch (_) {}
  document.body.removeChild(ta);
}
