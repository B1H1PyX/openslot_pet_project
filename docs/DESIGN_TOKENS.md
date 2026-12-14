# OpenSlot design tokens

**Canonical palette and usage rules.** Derived from colour, contrast (WCAG AA) and
colour-blindness audits. Every colour in the product comes from a CSS custom property.

**Source of truth is the CSS, not this file.** If they disagree, the CSS wins and this
document is stale — fix the document.

## One palette, two themes

| Theme | Declared in | Selector | Used by |
|-------|-------------|----------|---------|
| Light (default) | `backend/app/static/css/app.css` | `:root` | Marketing, auth, owner cabinet, public booking |
| Dark | `backend/app/static/css/admin.css` | `.body-admin` | Admin console only |

The dark theme **re-points the same token names** at a dark ramp — it does not invent a
parallel vocabulary. A component written against `--card`, `--ink` and `--accent` therefore
works in both themes without a single theme-specific rule.

> **Never declare `:root` outside `app.css`.** `admin.css` was written that way once, and
> `--card` resolved to a different colour depending on which page you were on. Scope theme
> overrides to `.body-admin`.

There is **no tenant-facing dark mode** and no `prefers-color-scheme` support. Dark is
admin-only (audit 14).

## Brand

OpenSlot is **teal on slate**. Teal (`--accent`) marks action and brand; slate carries
structure and text.

**Purple, indigo, violet, fuchsia and multi-hue gradients are off-brand** and must be rejected
in review. The product is currently clean of them (audit 12) — keep it that way. The dark
bands are slate→teal (`#0b1424` → `#134e4a`), not the indigo→pink "AI SaaS" look.

**Hue is reserved for state** (booking / subscription status). A category or industry label
must not borrow a status colour — that was the single most-repeated finding across audits 02,
04 and 15. Use the colourless `.vertical-tag` chip instead.

---

## Light theme (`:root` in `app.css`)

### Surfaces

| Token | Value | Role |
|-------|-------|------|
| `--bg` | `#eef2f6` | App page canvas (under the teal radial gradient) |
| `--bg-deep` | `#e2e8f0` | Deepest app surface; bottom of the body gradient, chips |
| `--card` | `#ffffff` | Card / panel surface |
| `--card-soft` | `#f8fafc` | Inset surfaces: disabled inputs, file buttons, `code` |
| `--chip` | `#e6ecf3` | Neutral chip fill (default badge, `.badge.off`, todo check marks) |

### Marketing shell

Marketing pages flatten the app's teal radial wash to one cool grey-blue canvas. These sit a
half-step lighter than `--bg` and are **not** interchangeable with it.

| Token | Value | Role |
|-------|-------|------|
| `--mkt-bg` | `#f2f5f9` | `.body-marketing` canvas |
| `--mkt-header-bg` | `rgba(242, 245, 249, 0.86)` | Sticky frosted header (pairs with `backdrop-filter`) |
| `--mkt-header-line` | `rgba(200, 212, 226, 0.7)` | Header hairline |
| `--mkt-footer-bg` | `#e9eef5` | Footer band — one step darker than the canvas, for depth |
| `--mkt-divider` | `rgba(148, 163, 184, 0.35)` | Footer copyright rule |

### Ink

Every tone clears 4.5:1 on `--card`. `--muted` also clears it on the darkest app surface
(`--bg-deep`); `--muted-2` does not.

| Token | Value | On `--card` | Role |
|-------|-------|-------------|------|
| `--ink` | `#0f172a` | 17.85 | Headings, strong text |
| `--ink-soft` | `#334155` | 10.35 | Labels, nav links, table body, chip text |
| `--muted` | `#55647a` | 6.02 | Secondary copy, hints, captions, table headers |
| `--muted-2` | `#64748b` | 4.76 | Lightest readable tone: placeholders, struck-out plan rows |
| `--muted-soft` | → `--muted` | 6.02 | Legacy alias for "de-emphasised but readable" |

`--muted-2` is the floor. It clears AA on `--card` (4.76) but **fails on `--bg`** (4.23) — put
it on white surfaces only.

### Brand

| Token | Value | Role |
|-------|-------|------|
| `--accent` | `#0f766e` | Primary action, links, focus ring (5.47 on white) |
| `--accent-hover` | `#0d5f59` | Primary hover |
| `--accent-deep` | `#134e4a` | Accent text **on tinted backgrounds** (nav pill, link hover) |
| `--accent-bright` | `#14b8a6` | Decorative highlights on dark bands only |
| `--accent-soft` | `rgba(15, 118, 110, 0.1)` | Tinted pill / hover fill |
| `--accent-line` | `rgba(15, 118, 110, 0.26)` | Accent hairline |
| `--accent-ink` | `#ffffff` | Text/icon **on an `--accent` fill** |
| `--accent-2` | `#b45309` | Amber secondary accent. **Not** a danger colour |
| `--link` / `--link-hover` | `--accent` / `--accent-deep` | Link ramp |

`--accent-bright` is 2.49:1 on white — failing even the 3:1 UI floor — but 7.52:1 on the dark
canvas. Never use it for text or icons on a light surface.

### Hairlines

| Token | Value | Role |
|-------|-------|------|
| `--line` | `#d9e1ea` | Default border |
| `--line-soft` | `#e8edf3` | Table row rules |
| `--line-strong` | `#c4d0dd` | Input borders, dashed empty states |
| `--line-hover` | `#adbccd` | Input hover border |

Hairlines are decorative and are not held to a text contrast ratio.

### Feedback

Each foreground clears 4.5:1 on its paired `-bg`; `-line` is the border tint. **Use the three
together** — never mix an `-bg` from one family with a `-line` from another.

| State | fg | bg | line | fg on bg |
|-------|----|----|------|----------|
| OK / active / confirmed | `--ok` `#115e59` | `--ok-bg` `#ecfdf5` | `--ok-line` `#a7f3d0` | 7.20 |
| Danger / cancelled / expired | `--danger` `#b91c1c` | `--danger-bg` `#fef2f2` | `--danger-line` `#fecaca` | 5.91 |
| Warning / pending / past due | `--warn` `#92400e` | `--warn-bg` `#fffbeb` | `--warn-line` `#fde68a` | 6.84 |
| Info / completed | `--info` `#1e40af` | `--info-bg` `#eff6ff` | `--info-line` `#bfdbfe` | 8.01 |

Telegram surfaces (`--tg`, `--tg-bubble`, `--tg-chat`) reproduce Telegram's own chrome in the
bot preview and are deliberately outside the brand palette. Do not reuse them.

### Elevation, radii, type, rhythm

| Group | Tokens | Rule |
|-------|--------|------|
| Neutral shadow | `--shadow-xs` · `--shadow-sm` · `--shadow` · `--shadow-lg` | Default for cards and controls |
| Accent shadow | `--shadow-accent-xs` · `--shadow-accent-sm` · `--shadow-accent` | Accent-filled / active elements only |
| Dark shadow | `--shadow-dark` | Controls on dark surfaces |
| Focus ring | `--ring` | Always paired with a visible `outline` |
| Radii | `--radius-sm` 10 · `--radius-md` 12 · `--radius` 14 · `--radius-lg` 18 · `--radius-xl` 24 · `--radius-pill` | Pick by component size, never a raw px |
| Type | `--font-display` (Syne 600–800) · `--font-body` (Figtree 400–700) · `--font-mono` | Display for h1/h2 and brand; body elsewhere |
| Scale | `--text-xs` … `--text-4xl` | Fluid `clamp()` above `--text-md`; no raw rem for headings |
| Rhythm | `--gutter` · `--section-y` · `--gap` · `--stack` · `--ease` | All spacing and easing goes through these |

---

## Dark theme (`.body-admin` in `admin.css`)

Same names, dark ramp:

| Token | Light | Dark |
|-------|-------|------|
| `--bg` | `#eef2f6` | `#0b1220` |
| `--bg-deep` | `#e2e8f0` | `#020617` |
| `--card` | `#ffffff` | `#152033` |
| `--card-soft` | `#f8fafc` | `#111827` |
| `--ink` | `#0f172a` | `#f8fafc` |
| `--ink-soft` | `#334155` | `#e2e8f0` |
| `--muted` | `#55647a` | `#94a3b8` |
| `--muted-2` | `#64748b` | `#7e8ba3` |
| `--accent` | `#0f766e` | `#2dd4bf` |
| `--accent-hover` | `#0d5f59` | `#5eead4` |
| `--accent-deep` | `#134e4a` | `#0f766e` |
| `--accent-bright` | `#14b8a6` | `#99f6e4` |
| `--accent-soft` | `rgba(15,118,110,.1)` | `rgba(45,212,191,.14)` |
| `--accent-line` | `rgba(15,118,110,.26)` | `rgba(45,212,191,.36)` |
| `--line` | `#d9e1ea` | `#243044` |
| `--line-soft` | `#e8edf3` | `#1f2937` |
| `--line-strong` | `#c4d0dd` | `#334155` |
| `--shadow*` | ink-tinted | `none` (elevation carried by surface colour) |
| `--ring` | teal 20% | `rgba(45,212,191,.28)` |

Dark ink ratios: `--ink` 15.60 and `--ink-soft` 13.24 on `--card`; `--muted` 6.37;
`--muted-2` 4.75 (the dark floor); `--accent` 8.77.

### The on-accent trap

The light theme fills buttons with deep teal and puts **white** on top (5.47). The dark theme
fills them with bright teal, where white is **1.86:1** — illegible. `--accent-ink` exists so a
single `.btn` rule can stay correct in both themes.

Two related traps, both currently handled in `admin.css`, worth remembering when adding admin
styles:

- `.btn.secondary` in `app.css` hard-codes a near-white fill. Unless the dark theme re-fills
  it, it renders white-on-white (~1:1).
- `.body-admin a { color: … }` also colours link-shaped buttons (`a.btn`), producing
  teal-on-teal at 3.70:1. Scope link colour with `a:not(.btn)`, or set `a.btn` explicitly.

---

## Components with colour rules

| Component | Rule |
|-----------|------|
| `.badge.<status>` | Status only. Fill `--<state>-bg`, text `--<state>`, border `--<state>-line` |
| `.vertical-tag` | Industry / category label. Always `--chip` + `--ink-soft`, never a status hue |
| `.btn` | `--accent` fill, `--accent-ink` text |
| `.btn.secondary` | Neutral surface, `--ink` text, `--line-strong` border |
| `.btn.danger` | `--danger` fill. Amber `--accent-2` is a warning accent, not destructive |
| `.pb-chip` | `--bg-deep` fill needs `--ink-soft`, not `--muted` |
| `.price-card li.no` | Line-through + `--muted-2`. Never `opacity` — it dropped this text to ~2.25:1 |

---

## Verified contrast matrix (light)

Computed from current token values, sRGB relative luminance. AA = 4.5:1 normal text.

| Foreground | Background | Ratio | |
|------------|------------|-------|---|
| `--ink` | `--card` | 17.85 | ✓ AAA |
| `--ink` | `--mkt-bg` | 16.33 | ✓ AAA |
| `--ink` | `--bg` | 15.87 | ✓ AAA |
| `--ink-soft` | `--card` | 10.35 | ✓ AAA |
| `--ink-soft` | `--chip` | 8.71 | ✓ AAA |
| `--muted` | `--card` | 6.02 | ✓ AA |
| `--muted` | `--card-soft` | 5.75 | ✓ AA |
| `--muted` | `--mkt-bg` | 5.50 | ✓ AA |
| `--muted` | `--bg` | 5.35 | ✓ AA |
| `--muted` | `--mkt-footer-bg` | 5.16 | ✓ AA |
| `--muted` | `--chip` | 5.06 | ✓ AA |
| `--muted` | `--bg-deep` | 4.88 | ✓ AA (floor) |
| `--muted-2` | `--card` | 4.76 | ✓ AA (floor) |
| `--muted-2` | `--bg` | 4.23 | ✗ do not use |
| `--accent` | `--card` | 5.47 | ✓ AA |
| `--accent` | `--ok-bg` | 5.20 | ✓ AA |
| `--accent` | `--mkt-bg` | 5.01 | ✓ AA |
| `--accent` | `--bg-deep` | 4.44 | ✗ use `--accent-deep` |
| `--accent-ink` | `--accent` | 5.47 | ✓ AA |
| `--accent-ink` | `--accent-hover` | 7.50 | ✓ AAA |
| `--accent-ink` | `--danger` | 6.47 | ✓ AA |
| `--accent-deep` | `--accent-soft` over `--card` | 8.23 | ✓ AAA |
| `--accent-deep` | `--accent-soft` over `--mkt-bg` | 7.56 | ✓ AAA |
| `--accent` | `--accent-soft` over `--mkt-bg` | 4.37 | ✗ historic failure, fixed via `--link-hover` |
| `--accent-bright` | `--card` | 2.49 | ✗ dark bands only |

---

## Rules for contributors

1. **Every `var(--x)` must resolve.** A dangling reference with no fallback makes the whole
   declaration invalid at computed-value time, so the property silently falls back to
   inherited/initial — a transparent header or an invisible glyph, with **no console error**.
   This has bitten the codebase twice: `--muted-soft` rendered its `#94a3b8` fallback at
   2.56:1 (audits 02, 08), and `--mkt-bg` / `--mkt-header-bg` / `--mkt-header-line` /
   `--mkt-footer-bg` / `--chip` were referenced with no fallback at all, blanking the
   marketing canvas, sticky header and footer band. Both are fixed. Never paper over a
   missing token with `var(--x, #hex)` — define the token.
2. **No new hex literals** in rules. Add a token, or use an existing one. The standing
   exceptions are surface gradients, shadows, and the Telegram preview.
3. **Accent text needs `--accent-deep` on any tint.** `--accent` as text is only safe on
   `--card`, `--card-soft`, `--mkt-bg` and `--ok-bg`. As a fill behind `--accent-ink` it is
   always fine.
4. **Contrast is measured against the surface the text actually sits on** — including tinted
   pills, where you must flatten the alpha over the backdrop first. An `rgba()` accent over a
   light page is much lighter than the accent itself, which is how the nav pill silently sat
   at 4.37:1.
5. **Don't dim with `opacity`** to signal de-emphasis; pick a lighter ink token. Opacity is
   for disabled controls only.
6. **Never redefine `:root` outside `app.css`.** Scope theme overrides to `.body-admin`.
7. **Colour is never the only signal** (WCAG 1.4.1). Teal-OK and amber-warn collapse toward
   each other under deuteranopia, so every status surface needs a second channel: a text
   label (the current pattern — keep it), a distinct icon **shape**, or a border style. Never
   ship a legend of colour swatches alone, or a lone coloured dot as the only indicator. Do
   not "fix" colourblindness by swapping teal for green; add shape and text instead.
8. **Watch the AA floors.** `--muted` on `--bg-deep` (4.88), `--muted-2` on `--card` (4.76)
   and dark `--muted-2` on `--card` (4.75) sit just above the line. Darkening any surface or
   lightening any of these breaks AA first.

## Checking

After any token or colour edit, run both mechanical checks:

```bash
# 1. every var(--x) resolves — a dangling ref renders as no colour at all
python -c "
import re, glob
d, u = set(), set()
for f in glob.glob('backend/app/static/css/*.css'):
    t = open(f, encoding='utf-8').read()
    d |= set(re.findall(r'^\s*(--[a-z0-9-]+)\s*:', t, re.M))
    u |= set(re.findall(r'var\(\s*(--[a-z0-9-]+)', t))
print('UNDEFINED:', sorted(u - d) or 'none')"
```

```bash
# 2. hex literals outside token declarations (82 today — the number must not grow)
rg -n '#[0-9a-fA-F]{3,8}' backend/app/static/css/app.css | rg -v '^\d+:\s*--'
```

Then re-compute any ratio you changed against the real backdrop.

---

## Audit index

| # | Audit | Focus |
|---|-------|-------|
| 01 | `audits/01-landing-colors.md` | Landing hero/CTA, translucent copy on gradients |
| 02 | `audits/02-pricing-colors.md` | Pricing cards, comparison table, `--muted-soft` failure |
| 03 | `audits/03-admin-colors.md` | Admin dark theme, light-theme specificity leaks |
| 04 | `audits/04-marketing-pages-colors.md` | About / contacts / use-cases, badge semantics |
| 05 | `audits/05-app-shell-colors.md` | Owner and admin shells |
| 06 | `audits/06-public-booking-colors.md` | Public booking flow, chips, placeholders |
| 07 | `audits/07-auth-colors.md` | Login / register |
| 08 | `audits/08-components-colors.md` | Buttons, inputs, badges, tables |
| 09 | `audits/09-chrome-colors.md` | Marketing header/footer, nav pill contrast |
| 11 | `audits/11-hex-sprawl.md` | Raw hex inventory, tokenisation targets |
| 12 | `audits/12-visual-slop.md` | Purple/AI-gradient and emoji check |
| 13 | `audits/13-visual-smoke.md` | Playwright smoke on `/`, `/pricing`, `/admin` |
| 14 | `audits/14-badges.md` | Status badge palette, light and dark |
| 15 | `audits/15-colorblind.md` | Use-of-colour (WCAG 1.4.1) |

Audit 10 was not delivered; its scope — the `:root` token set itself — is covered by this
document.

## Known open items

Tracked so they are not rediscovered. None block release.

| Item | Source | Note |
|------|--------|------|
| `.vertical-tag` has no CSS rule | 04 | Used ~10× in `use_cases.html`; renders unstyled. Needs `--chip` + `--ink-soft` per the component table above |
| `--accent-ink` is not re-pointed in the dark theme | 03 | `admin.css` sets `.btn` background and colour explicitly instead, so nothing is broken — but the token's purpose is unrealised |
| Legacy `--d-*` block still in `:root` | 03, 11 | 17 tokens, now unused after the move to `.body-admin` re-pointing. Dead code, safe to delete |
| `--mkt-divider`, `--muted-soft`, `--section-y` currently unused | — | Keep `--muted-soft` as a defensive alias; the others are candidates for cleanup |
| Hero secondary copy is translucent over the teal gradient stop | 01 | ~3.3–3.7:1 at the teal end |
| Accent rgba tints hardcoded at many one-off alphas | 08, 11 | ~30 occurrences; consider a named tint scale |
| 14 decorative emoji in the landing use-case grid | 12 | Brand polish |
| Bot online indicator is a colour-only dot | 15 | Add shape or text |
