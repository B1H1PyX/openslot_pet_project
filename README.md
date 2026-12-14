# OpenSlot

[![CI](https://github.com/B1H1PyX/openslot_pet_project/actions/workflows/ci.yml/badge.svg)](https://github.com/B1H1PyX/openslot_pet_project/actions/workflows/ci.yml)
[![Pages](https://github.com/B1H1PyX/openslot_pet_project/actions/workflows/pages.yml/badge.svg)](https://b1h1pyx.github.io/openslot_pet_project/)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688)
![React](https://img.shields.io/badge/React-19%20%2B%20TypeScript-61dafb)
![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-261230)

[![Live demo](https://img.shields.io/badge/%E2%96%B6%20Live%20demo-open%20in%20browser-0f6b5c?style=for-the-badge)](https://b1h1pyx.github.io/openslot_pet_project/demo/)
[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/B1H1PyX/openslot_pet_project?quickstart=1)

| | |
|---|---|
| **Live demo** | https://b1h1pyx.github.io/openslot_pet_project/demo/ (opens instantly, API simulated in the browser) |
| **Full stack** | the Codespaces button above: real backend, about 3 minutes to start |
| **Showcase site** | https://b1h1pyx.github.io/openslot_pet_project/ |
| **Demo login** | `demo@openslot.local` / `demo-password` |
| **Test cards** | `4242 4242 4242 4242` pays, `4000 0000 0000 0002` is declined; any future expiry, any CVV |

![Public booking page](site/img/public-slots.png)

---

**OpenSlot is a multi-tenant SaaS for small businesses: online booking, a shop window and a café menu.**
Customers book or order by themselves through the business's Telegram bot, a Telegram Mini App
or a public page `/b/<slug>`. The owner runs everything from a web cabinet and pays for the
subscription by card or by bank transfer.

> This is a pet project. The payment gateway runs in **sandbox mode**: no real money moves and
> no external payment API is called. The integration is built the way real providers work, so a
> real provider is one adapter away.

## Try it

**Instant live demo.** Open https://b1h1pyx.github.io/openslot_pet_project/demo/ — the login form is
already filled with the demo account. This is the real React cabinet built with `npm run build:demo`:
the HTTP API is replaced by an in-browser mock (`frontend/src/demo/`) that keeps its data in
`localStorage`, follows the backend's plans, limits and sandbox test cards, and adds the client
booking page `/b/studio-demo` and the hosted checkout page. Nothing leaves your browser;
*Reset demo* in the top bar starts over. The mock is never compiled into the production bundle
(CI checks that).

**Full stack in the browser, no install.** Press *Open in GitHub Codespaces*. The container installs the
dependencies, builds the React cabinet, creates a demo studio and starts the server. When port
8000 opens, sign in with the demo account.

A suggested tour:

1. Open the public page `/b/studio-demo`, pick a service and a time, and book as a customer.
2. Sign in at `/auth/login`. The cabinet `/app` shows appointments, services, schedule and the bot.
3. Go to `/app/billing` and press **Pay**. On the checkout page use `4242 4242 4242 4242`:
   the plan is activated by a signed gateway callback.
4. Try `4000 0000 0000 0002` to see a declined payment and a retry.
5. Open the platform admin `/admin`: payments show "card •••• 4242", next to bank transfers.

**Locally.** You need Python 3.11+ and Node 20+.

```bash
make install     # venv, pip + npm dependencies, .env from .env.example, git hooks
make frontend    # build the React cabinet into frontend/dist
make demo        # demo studio with services, appointments and reviews
make run         # http://127.0.0.1:8000
```

With Docker: `make docker-up` starts Postgres, Redis, the API and the bot supervisor. The image builds
the React cabinet itself.

## Features

| Area | What it does |
|---|---|
| Languages and themes | Every page in Ukrainian and English with a switch that is remembered per browser (a cookie for server pages, `localStorage` for the React cabinet). Light and dark themes that follow the system by default. |
| Booking | Free slots from working hours, breaks and service length. Double booking is blocked with a row lock. Waitlist. Reminders 24 hours before the visit. |
| Shop and café | Catalog with variants and stock, cart, orders, tables. Price-list import from XML (YML, CommerceML), CSV, JSON, Excel or a URL. |
| Telegram | One bot per business, hosted by the platform: webhooks in production, long-polling locally, no action from the owner. Mini App. Dialog builder with live preview. Channel-subscription gate. Platform support bot. |
| Cabinet | React SPA (appointments, services, schedule, bot, billing) plus server-rendered screens (CRM board, catalog, builders). Team roles owner / admin / staff. Several projects per account. |
| CRM | Customer stages, tasks, webhooks to an external CRM, Google Sheets or Telegram. |
| Billing | Plans plus a subscription builder with add-ons, trial, annual billing, referrals, an internal wallet, **card payments**. |
| Admin | Plans and prices, acquiring, payments, businesses, users, audit log, support inbox. |
| Ops | `/health` and `/ready`, JSON logs, Docker Compose for dev and prod, multi-stage image, `pg_dump` backups, smoke script. |

## Architecture

```mermaid
flowchart LR
    subgraph Clients
        TG[Telegram: bot + Mini App]
        WEB[Public page /b/slug]
        SPA[React cabinet /app]
    end
    TG -- webhook --> API
    WEB --> API
    SPA -- JSON + CSRF --> API
    subgraph API[FastAPI]
        R[Routers api/*] --> S[Services<br/>booking · billing · payments · catalog · crm]
        S --> DB[(PostgreSQL / SQLite)]
    end
    S -- PaymentGateway protocol --> PG[SandboxGateway]
    S -- net_guard --> EXT[Tenant URLs: CRM webhooks, price lists]
    SUP[Bot supervisor] --> TG
    REM[Reminders worker] --> TG
```

- **Layers.** Routers are thin (`app/api`). Business rules live in `app/services`, models in `app/db`.
- **Multi-tenancy.** The business comes from the session and the membership (`get_user_business`).
  Every write checks `obj.business_id`. Isolation tests check that cabinet A cannot see cabinet B.
- **Strangler migration to React.** FastAPI serves `frontend/dist` for the React routes. The rest of the
  cabinet stays on Jinja and moves over screen by screen ([docs/SPA_CUTOVER.md](docs/SPA_CUTOVER.md)).
- **Schema changes.** `create_all` plus idempotent `ADD COLUMN IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS`
  at startup. CI boots the app twice against a real PostgreSQL.
- Architecture decision record: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Card payments (sandbox gateway)

`app/services/payments` follows the flow of real providers (LiqPay, WayForPay, Stripe Checkout):
hosted checkout, charge, **signed callback**. Routes and billing only know the `PaymentGateway`
protocol, so a real provider is one new adapter. The same flow pays for a plan, an add-on bundle
and a wallet top-up.

```mermaid
sequenceDiagram
    participant O as Owner (React /app/billing)
    participant A as OpenSlot API
    participant G as PaymentGateway (sandbox)
    O->>A: POST /api/cabinet/billing/checkout {plan, period}
    A->>A: price on the server · PaymentRecord(pending, order_id)
    A-->>O: {redirect: /pay/{order_id}}
    O->>A: POST /pay/{order_id} (card)
    A->>G: charge(order_id, amount, card)
    G-->>A: data=base64(json), signature=HMAC-SHA256
    A->>A: verify · check amount · apply once
    A-->>O: 303 /pay/{order_id}/result
    Note over G,A: the same callback is accepted at POST /payments/webhook/sandbox
```

- **Prices are computed on the server only.** A callback with a different amount is rejected (409).
- **HMAC-SHA256 with `hmac.compare_digest`.** The gateway key is derived from `SECRET_KEY`, not equal to it.
- **Idempotent.** A replayed callback does not extend the subscription twice. Paying early adds the
  new period after the paid one, and paying during the trial keeps the trial days.
- **Orders expire after 30 minutes.** A new checkout closes abandoned ones, so the "3 pending payments"
  limit never locks the owner out.
- **The card number and CVV are never stored or logged.** Only the last 4 digits and the brand are kept.
  Luhn and expiry checks.
- **Someone else's order returns 404.** 5 card attempts per order. An admin cannot confirm a card payment by hand.
- **Outside DEBUG the sandbox is off** unless `PAYMENT_SANDBOX_PUBLIC=true` is set for a public demo.

| Test card | Result |
|---|---|
| `4242 4242 4242 4242` | success |
| `5555 5555 5555 4444` | success (Mastercard) |
| `4000 0000 0000 0002` | declined by the bank |
| `4000 0000 0000 9995` | insufficient funds |

## Security

- Session cookie `HttpOnly`, `SameSite=Lax`, `Secure` in production. JSON writes from the SPA need
  `X-CSRF-Token` and a same-origin `Origin`.
- The app **refuses to start** with a weak `SECRET_KEY` or the demo address in `ADMIN_EMAILS` in production,
  and when `DEBUG` was left on behind a public `https` address.
- The session is rotated on sign-in and sign-up. A deactivated user loses access at once.
- bcrypt runs off the event loop. Unknown e-mails are checked against a dummy hash, so timing does not
  reveal which accounts exist. Passwords have at least 8 characters.
- Rate limits: sign-in (per IP and e-mail, and per IP), sign-up, public forms and orders, card attempts.
- Telegram webhooks: a secret per bot, constant-time comparison, fail-closed without a secret.
- The owner links their Telegram only through a signed HMAC deep link from the cabinet. A tenant's bot
  does not accept bookings for another business.
- **SSRF.** CRM webhooks and price-list import by URL go through `net_guard`: private networks are refused,
  the address of the actual connection is checked (DNS rebinding), the response size is capped and the
  whole call has one deadline.
- File import: `defusedxml`, zip-bomb guard for XLSX, size limits.
- Image upload: type checked by magic bytes, capped streaming read.
- Stock: atomic `UPDATE … WHERE stock >= qty`, returned to stock on cancellation.
- The container runs as a non-root user. CI runs `bandit`, `pip-audit`, `npm audit` and `gitleaks`.

## Quality

```bash
make lint        # ruff + oxlint + tsc
make test        # pytest (builds the frontend first)
make cov         # pytest with coverage
make security    # bandit + pip-audit + npm audit
make check       # everything CI runs
```

GitHub Actions: frontend (lint, build, audit), tests on Python 3.11 and 3.12 with coverage of at least 70%,
two boots against PostgreSQL with `/ready`, a security scan, a Docker image build.
Dependabot watches pip, npm, GitHub Actions and the base image. Over 300 tests, unit and integration
through an ASGI client.

## Project layout

```
backend/
  app/
    api/            # routes: auth, spa_*, cabinet/*, public, miniapp, admin, payments, telegram_webhook
    services/       # booking, billing, plans, payments/, catalog_import, crm, net_guard, wallet, ...
    db/             # SQLAlchemy 2 async models
    bot/            # aiogram 3: booking dialog, bot supervisor, support bot
    workers/        # reminders
    templates/      # Jinja2 (public pages, admin, part of the cabinet)
  tests/            # pytest: unit + integration through an ASGI client
frontend/           # React 19 + TypeScript + Vite: the /app cabinet
  src/demo/         # in-browser API mock for the GitHub Pages demo (demo builds only)
site/               # GitHub Pages showcase; the demo is published under /demo/
docs/               # ADR, deployment, SPA migration, CRM, add-ons, design tokens
scripts/            # demo data, smoke test, database backup
.devcontainer/      # Codespaces: one-click demo
```

## Known limits

- The rate limiter and the bot dialog state (`MemoryStorage`) live in process memory, so the API is
  meant to run as one replica. Scaling out needs Redis storage for both.
- Migrations only add columns and indexes. Renames and type changes need Alembic.
- The payment gateway is a sandbox. A real provider plugs in as a new `PaymentGateway` adapter.
- On SQLite `SELECT … FOR UPDATE` locks nothing, so the double-booking guarantee holds on PostgreSQL only.
- The ready-made bot message templates and the default bot button texts are in Ukrainian: they are
  content a business sends to its own customers, not interface text.

Deployment guide: [docs/RELEASE.md](docs/RELEASE.md). Checklist: [docs/PROD_LAUNCH_CHECKLIST.md](docs/PROD_LAUNCH_CHECKLIST.md).
History of changes: [CHANGELOG.md](CHANGELOG.md).

---

Pet project for a portfolio. Source shown for review; all rights reserved.
