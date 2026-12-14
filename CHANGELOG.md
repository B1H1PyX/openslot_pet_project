# Changelog

All notable changes to OpenSlot. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and versions follow [Semantic Versioning](https://semver.org/).

## [1.3.0] - 2026-12-14

### Added
- English version of every server-rendered page: marketing site, sign-in, the business's public
  booking and product pages, the Telegram Mini App, checkout, the Jinja dashboard and the platform
  admin. Ukrainian stays the source text: templates wrap it in `_()`, Python in `tr()`, and the
  English lives in `backend/app/i18n_en/`.
- UA/EN switch in the dashboard sidebar, the site header and the admin sidebar. The choice is kept
  in the `openslot_lang` cookie and shared with the React cabinet; without it the browser language
  decides.
- `python -m app.core.i18n_audit` lists untranslated text, and tests fail on Ukrainian text left
  outside `_()` or on a string with no English.

### Fixed
- Delete confirmations on the services, products and time-block pages: the dialog text now stays
  valid inside the HTML attribute.

### Changed
- README is now English only.

### Known limits
- Business data (names, services, descriptions) and the ready-made bot message templates stay in the
  language they were written in; bot texts are content the business sends to its own customers.

## [1.2.0] - 2026-12-14

### Added
- English version of the React cabinet, sign-in pages and the live demo (UI copy, dates, statuses,
  plans and the demo API's messages and seeded services). Language switch in the sidebar, on the
  sign-in pages and in Settings; the default follows the browser and is shared with the showcase site.
- Dark theme switch in the cabinet sidebar and on the sign-in pages; the theme follows the system by
  default, is applied before first paint and is shared with the Jinja pages (`openslot-theme`).
- Dark theme for the GitHub Pages showcase site.

### Fixed
- Jinja cabinet on phones: a later style rule kept the 260px sidebar next to the page, squeezing the
  content to about 110px. The sidebar now collapses to a header bar with a "Menu" button under 900px.
- React cabinet sidebar scrolled away with long pages, hiding Settings and Log out; it is now sticky
  and full height. On phones it collapses to a header bar with a "Menu" button instead of taking half
  the first screen.
- "Customers" and "Settings" in the React sidebar opened a placeholder with the real server, although
  the server has full pages there; they now load the real pages.
- The Jinja settings page put its theme card inside the `<title>` block, so the tab title showed HTML
  and the card was missing from the page.
- A new cabinet section opens at the top instead of at the previous page's scroll position.
- The demo banner kept white text on a light teal background in dark mode.

## [1.1.0] - 2026-12-14

### Added
- Instant live demo on GitHub Pages at `/openslot_pet_project/demo/`: the React cabinet built with
  `npm run build:demo` (`vite --mode demo`), with the HTTP API served by an in-browser mock backed by
  `localStorage`. Seeded studio "Студія Лілія", services with plan limits, upcoming appointments,
  Telegram-bot settings and billing with the sandbox checkout (`4242…` pays, `4000 0000 0000 0002`
  declines). The demo also has the client booking page `/b/studio-demo`, a prefilled demo login
  and a "reset demo" control.
- Pages workflow builds the demo and deploys it together with the showcase site; `404.html` keeps
  deep links into the demo working.
- "Live demo" buttons on the showcase site and in the README, next to the Codespaces button.

### Changed
- The React router takes its basename from Vite's `base`, so the cabinet can be served under a sub-path.
- The placeholder page links through the router instead of a hard-coded `/app/services` URL.

### Security
- The demo mock is compiled only in `--mode demo`: the Vite config refuses `VITE_DEMO` in other modes
  and CI fails if the production bundle contains any demo code (`npm run check:bundle`).

## [1.0.0] - 2026-12-14

### Added
- Card payments through a sandbox gateway behind a `PaymentGateway` protocol: hosted checkout,
  HMAC-SHA256 signed callbacks, idempotent confirmation, 30-minute order TTL, Luhn and expiry checks.
  One flow pays for a plan, an add-on bundle and a wallet top-up.
- `/api/cabinet/billing/checkout` for the React cabinet; the pay button shows the exact amount
  checkout will charge, add-ons and discounts included.
- Admin payments list marks card payments with the last 4 digits; card payments cannot be confirmed by hand.
- `net_guard` for outbound calls to tenant URLs: private networks refused, peer address checked
  against DNS rebinding, capped body, one deadline. Used by CRM webhooks and price-list import by URL.
- GitHub Codespaces demo (`.devcontainer/`), a seeded demo studio and account, GitHub Pages showcase.
- Multi-stage Docker image that builds the React cabinet; runs as a non-root user.
- CI: frontend job, coverage gate, PostgreSQL double boot, `bandit`, `pip-audit`, `npm audit`, `gitleaks`;
  Dependabot for pip, npm, Actions and Docker.

### Changed
- CRM webhooks are sent after the response, so a slow endpoint no longer delays a customer's booking.
- Paying early extends the paid period; paying during the trial keeps the trial days.
- Prices render as "650 грн" instead of "650.00 грн"; dates render in the business time zone.

### Security
- Session rotation on sign-in and sign-up; deactivated users lose existing sessions.
- bcrypt off the event loop, dummy-hash check for unknown e-mails, 8-character password minimum.
- Rate limits for sign-in (IP and IP+e-mail), sign-up, public forms, orders and card attempts.
- Owner binding to a bot only through a signed deep link; tenant bots refuse other businesses.
- Constant-time comparison of Telegram webhook secrets.
- `defusedxml`, XLSX zip-bomb guard, magic-byte image checks with a capped read.
- Atomic stock decrement and stock return on cancellation; appointment status transitions enforced.
- Refuse to boot with a weak `SECRET_KEY` or the demo admin e-mail in production, and with `DEBUG`
  left on behind a public https address.

### Fixed
- Booking with a malformed slot, an inactive service or an invalid phone returned 500.
- A returning customer's name was overwritten by whatever was typed in the booking form.
- Abandoned card orders blocked new payments once three were pending.
- The "Cabinet" header button had dark text on a dark background.
- The booking date picker offered yesterday after midnight (UTC vs local date).

## [0.9.0] - 2026-09-21

### Added
- React 19 + TypeScript cabinet (`/app`, services, appointments, schedule, bot, billing) served by
  FastAPI from `frontend/dist`, with JSON APIs protected by a CSRF token and an Origin check.
- Isolation tests: one cabinet cannot read or change another.

### Changed
- Sign-in and sign-up screens moved to the React app; friendlier copy across the cabinet.
- Dark theme without cream highlights on empty states.

## [0.8.0] - 2026-09-14

### Added
- Subscription builder: choose a plan and add-ons, pay from the internal wallet.
- One-command VPS deployment pack and release guide.

### Fixed
- Wallet payment for a builder bundle now respects the saved builder snapshot.

## [0.7.0] - 2026-08-22

### Changed
- The API process hosts Telegram bots through long-polling in local development, so `/app/bot`
  works without a second process.

## [0.6.0] - 2026-08-17

### Added
- Shops and cafés: catalog with variants and stock, cart, orders, tables.
- Telegram Mini App with a live theme and layout constructor.
- CRM board with stages and tasks, CRM webhooks.
- Full platform admin: plans, acquiring, businesses, users, audit log, support inbox.
- Product import that groups variants by colour and modification.

## [0.5.0] - 2026-08-13

### Added
- Five pricing tiers with real entitlements, trial and annual billing, custom-priced plan handling.
- Reviews with moderation, portfolio, waitlist, cancellation policy, QR code and share kit.
- Admin overview dashboard.

### Changed
- Design pass on the billing, schedule, contacts and use-case pages; better text contrast.

## [0.1.0] - 2026-08-10

### Added
- First MVP: businesses, services, working hours, free-slot calculation, public booking page,
  owner cabinet, Telegram booking bot and reminder worker on FastAPI with SQLAlchemy 2 async.

[1.3.0]: https://github.com/B1H1PyX/openslot_pet_project/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/B1H1PyX/openslot_pet_project/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/B1H1PyX/openslot_pet_project/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/B1H1PyX/openslot_pet_project/releases/tag/v1.0.0
