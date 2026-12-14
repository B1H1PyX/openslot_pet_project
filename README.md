# OpenSlot

[![CI](https://github.com/B1H1PyX/openslot_pet_project/actions/workflows/ci.yml/badge.svg)](https://github.com/B1H1PyX/openslot_pet_project/actions/workflows/ci.yml)
[![Pages](https://github.com/B1H1PyX/openslot_pet_project/actions/workflows/pages.yml/badge.svg)](https://b1h1pyx.github.io/openslot_pet_project/)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688)
![React](https://img.shields.io/badge/React-19%20%2B%20TypeScript-61dafb)
![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-261230)

**[English](#english) · [Українська](#українська)**

[![Live demo](https://img.shields.io/badge/%E2%96%B6%20Live%20demo-open%20in%20browser-0f6b5c?style=for-the-badge)](https://b1h1pyx.github.io/openslot_pet_project/demo/)
[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/B1H1PyX/openslot_pet_project?quickstart=1)

| | |
|---|---|
| **Live demo** | https://b1h1pyx.github.io/openslot_pet_project/demo/ (opens instantly, API simulated in the browser) |
| **Full stack** | the Codespaces button above: real backend, about 3 minutes to start |
| **Showcase site** | https://b1h1pyx.github.io/openslot_pet_project/ |
| **Demo login** | `demo@openslot.local` / `demo-password` |
| **Test card** | `4242 4242 4242 4242`, any future expiry, any CVV |

![Public booking page](site/img/public-slots.png)

---

## English

**OpenSlot is a multi-tenant SaaS for small businesses: online booking, a shop window and a café menu.**
Customers book or order by themselves through the business's Telegram bot, a Telegram Mini App
or a public page `/b/<slug>`. The owner runs everything from a web cabinet and pays for the
subscription by card or by bank transfer.

> This is a pet project. The payment gateway runs in **sandbox mode**: no real money moves and
> no external payment API is called. The integration is built the way real providers work, so a
> real provider is one adapter away.

### Try it

**Instant live demo.** Open https://b1h1pyx.github.io/openslot_pet_project/demo/ — the login form is
already filled with the demo account. This is the real React cabinet built with `npm run build:demo`:
the HTTP API is replaced by an in-browser mock (`frontend/src/demo/`) that keeps its data in
`localStorage`, follows the backend's plans, limits and sandbox test cards, and adds the client
booking page `/b/studio-demo` and the hosted checkout page. Nothing leaves your browser;
*Reset demo* in the top bar starts over. The cabinet speaks Ukrainian and English and has a dark
theme (switches in the sidebar; defaults follow your browser). The mock is never compiled into the production bundle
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

### Features

| Area | What it does |
|---|---|
| Booking | Free slots from working hours, breaks and service length. Double booking is blocked with a row lock. Waitlist. Reminders 24 hours before the visit. |
| Shop and café | Catalog with variants and stock, cart, orders, tables. Price-list import from XML (YML, CommerceML), CSV, JSON, Excel or a URL. |
| Telegram | One bot per business, hosted by the platform: webhooks in production, long-polling locally, no action from the owner. Mini App. Dialog builder with live preview. Channel-subscription gate. Platform support bot. |
| Cabinet | React SPA (appointments, services, schedule, bot, billing) plus server-rendered screens (CRM board, catalog, builders). Team roles owner / admin / staff. Several projects per account. |
| CRM | Customer stages, tasks, webhooks to an external CRM, Google Sheets or Telegram. |
| Billing | Plans plus a subscription builder with add-ons, trial, annual billing, referrals, an internal wallet, **card payments**. |
| Admin | Plans and prices, acquiring, payments, businesses, users, audit log, support inbox. |
| Ops | `/health` and `/ready`, JSON logs, Docker Compose for dev and prod, multi-stage image, `pg_dump` backups, smoke script. |

### Architecture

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

### Card payments (sandbox gateway)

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

### Security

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

### Quality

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

### Project layout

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

### Known limits

- The rate limiter and the bot dialog state (`MemoryStorage`) live in process memory, so the API is
  meant to run as one replica. Scaling out needs Redis storage for both.
- Migrations only add columns and indexes. Renames and type changes need Alembic.
- The payment gateway is a sandbox. A real provider plugs in as a new `PaymentGateway` adapter.
- On SQLite `SELECT … FOR UPDATE` locks nothing, so the double-booking guarantee holds on PostgreSQL only.

Deployment guide: [docs/RELEASE.md](docs/RELEASE.md). Checklist: [docs/PROD_LAUNCH_CHECKLIST.md](docs/PROD_LAUNCH_CHECKLIST.md).
History of changes: [CHANGELOG.md](CHANGELOG.md).

---

## Українська

**OpenSlot — мультитенантний SaaS для малого бізнесу: онлайн-запис, вітрина-магазин і меню закладу.**
Клієнти записуються або замовляють самі: через Telegram-бота бізнесу, Telegram Mini App чи публічну
сторінку `/b/<slug>`. Власник керує всім у веб-кабінеті й оплачує підписку карткою або переказом.

> Це пет-проєкт. Платіжний шлюз працює в **тестовому режимі (sandbox)**: реальні гроші не списуються,
> зовнішні платіжні API не викликаються. Інтеграція побудована так, як працюють справжні провайдери,
> тож реальний провайдер підключається одним адаптером.

### Як подивитись

**Миттєве живе демо.** Відкрийте https://b1h1pyx.github.io/openslot_pet_project/demo/ — форма входу
вже заповнена демо-акаунтом. Це справжній React-кабінет, зібраний через `npm run build:demo`:
HTTP API замінено моком у браузері (`frontend/src/demo/`), який зберігає дані в `localStorage`,
повторює тарифи, ліміти й тестові картки бекенду та додає клієнтську сторінку запису `/b/studio-demo`
і сторінку оплати. Кабінет українською та англійською, є темна тема (перемикачі в боковому меню;
за замовчуванням як у браузері). Нічого не йде за межі вашого браузера; *Скинути демо* у верхній смузі починає
з нуля. У продакшн-збірку мок не потрапляє (це перевіряє CI).

**Повний стек у браузері, без встановлення.** Натисніть *Open in GitHub Codespaces*. Контейнер встановить
залежності, збере React-кабінет, створить демо-студію й запустить сервер. Коли відкриється порт 8000,
увійдіть демо-акаунтом: `demo@openslot.local` / `demo-password`.

Що спробувати:

1. Публічна сторінка `/b/studio-demo`: обрати послугу й час, записатися як клієнт.
2. Вхід на `/auth/login`. Кабінет `/app`: записи, послуги, графік, бот.
3. `/app/billing` → **Оплатити**. На сторінці оплати картка `4242 4242 4242 4242`:
   тариф активує підписаний callback шлюзу.
4. Картка `4000 0000 0000 0002` покаже відмову банку й повторну спробу.
5. Адмінка платформи `/admin`: платежі з позначкою «картка •••• 4242» поруч із переказами.

**Локально.** Потрібні Python 3.11+ і Node 20+.

```bash
make install     # venv, pip + npm залежності, .env з .env.example, git hooks
make frontend    # збірка React-кабінету в frontend/dist
make demo        # демо-студія з послугами, записами й відгуками
make run         # http://127.0.0.1:8000
```

Через Docker: `make docker-up` запускає Postgres, Redis, API й супервізор ботів. Образ сам збирає React-кабінет.

### Можливості

| Область | Що вміє |
|---|---|
| Запис | Вільні слоти з графіка, перерв і тривалості послуги. Подвійний запис блокується row lock. Лист очікування. Нагадування за 24 години. |
| Магазин і заклад | Каталог з варіантами й залишками, кошик, замовлення, столики. Імпорт прайсу з XML (YML, CommerceML), CSV, JSON, Excel або за посиланням. |
| Telegram | Один бот на бізнес, платформа хостить його сама: вебхуки в prod, long-polling локально, власник нічого не запускає. Mini App. Конструктор діалогу з live-превʼю. Перевірка підписки на канал. Бот підтримки платформи. |
| Кабінет | React SPA (записи, послуги, графік, бот, підписка) і серверні екрани (CRM-дошка, каталог, конструктори). Ролі команди owner / admin / staff. Кілька проєктів на акаунт. |
| CRM | Стадії клієнтів, задачі, вебхуки в зовнішню CRM, Google Sheets або Telegram. |
| Білінг | Тарифи й конструктор підписки з аддонів, trial, річна оплата, рефералка, внутрішній баланс, **оплата карткою**. |
| Адмінка | Тарифи й ціни, еквайринг, платежі, бізнеси, користувачі, журнал дій, inbox підтримки. |
| Ops | `/health` і `/ready`, JSON-логи, Docker Compose для dev і prod, multi-stage образ, бекапи `pg_dump`, smoke-скрипт. |

### Архітектура

Діаграма вище, в англійській частині, однакова для обох мов.

- **Шари.** Роутери тонкі (`app/api`), бізнес-правила в `app/services`, моделі в `app/db`.
- **Мультитенантність.** Бізнес визначається з сесії й членства (`get_user_business`). Кожна зміна
  перевіряє `obj.business_id`. Тести ізоляції: кабінет A не бачить кабінет B.
- **Поступовий перехід на React.** FastAPI віддає `frontend/dist` для React-маршрутів, решта кабінету
  лишається на Jinja й переїжджає екран за екраном ([docs/SPA_CUTOVER.md](docs/SPA_CUTOVER.md)).
- **Зміни схеми.** `create_all` та ідемпотентні `ADD COLUMN IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS`
  на старті. CI двічі запускає застосунок на справжньому PostgreSQL.
- Архітектурне рішення (ADR): [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Оплата карткою (тестовий шлюз)

`app/services/payments` повторює схему справжніх провайдерів (LiqPay, WayForPay, Stripe Checkout):
hosted checkout, списання, **підписаний callback**. Роути й білінг знають лише протокол `PaymentGateway`,
тому реальний провайдер — це один новий адаптер. Тим самим шляхом оплачуються тариф, збірка аддонів і
поповнення балансу.

- **Ціна рахується лише на сервері.** Callback з іншою сумою відхиляється (409).
- **HMAC-SHA256 і `hmac.compare_digest`.** Ключ шлюзу виведений із `SECRET_KEY`, а не дорівнює йому.
- **Ідемпотентність.** Повторний callback не продовжує підписку вдруге. Дострокова оплата додає період
  після вже оплаченого, а оплата під час trial зберігає дні пробного періоду.
- **Замовлення живе 30 хвилин.** Нова оплата закриває покинуті, тому ліміт «3 платежі в очікуванні»
  не блокує власника.
- **Номер картки й CVV ніде не зберігаються й не логуються.** Лишаються тільки останні 4 цифри й бренд.
  Перевірка Луна й терміну дії.
- **Чуже замовлення повертає 404.** 5 спроб картки на замовлення. Адмін не може вручну підтвердити
  картковий платіж.
- **Поза DEBUG тестовий шлюз вимкнений**, якщо не ввімкнути `PAYMENT_SANDBOX_PUBLIC=true` для публічного демо.

Тестові картки — у таблиці в англійській частині.

### Безпека

- Cookie сесії `HttpOnly`, `SameSite=Lax`, `Secure` у prod. JSON-записи SPA вимагають `X-CSRF-Token`
  і `Origin` того самого сайту.
- Застосунок **не стартує** зі слабким `SECRET_KEY` чи демо-адресою в `ADMIN_EMAILS` у prod, а також
  якщо `DEBUG` забули вимкнути на публічній `https`-адресі.
- Сесія перевипускається при вході й реєстрації. Деактивований користувач втрачає доступ одразу.
- bcrypt працює поза event loop. Для невідомого e-mail перевіряється dummy-хеш, тож час відповіді не
  видає, які акаунти існують. Пароль — від 8 символів.
- Rate limit: вхід (IP+e-mail та окремо IP), реєстрація, публічні форми й замовлення, спроби оплати.
- Вебхуки Telegram: секрет на кожного бота, порівняння за сталий час, без секрету запит відхиляється.
- Власник привʼязує Telegram лише через підписане HMAC deep-link з кабінету. Бот одного бізнесу не
  приймає записи в інший.
- **SSRF.** CRM-вебхуки й імпорт за посиланням ідуть через `net_guard`: приватні мережі заборонені,
  перевіряється IP фактичного зʼєднання (DNS rebinding), розмір відповіді обмежений, на весь запит
  один таймаут.
- Імпорт файлів: `defusedxml`, захист від zip-bomb у XLSX, ліміти розміру.
- Фото: тип за magic bytes, потокове читання з лімітом.
- Склад: атомарне `UPDATE … WHERE stock >= qty`, повернення на склад при скасуванні.
- Контейнер працює від непривілейованого користувача. CI запускає `bandit`, `pip-audit`, `npm audit`, `gitleaks`.

### Якість

Команди `make lint`, `make test`, `make cov`, `make security`, `make check` — як в англійській частині.
GitHub Actions: frontend (lint, build, audit), тести на Python 3.11 і 3.12 з покриттям від 70%, подвійний
запуск на PostgreSQL з `/ready`, security-скан, збірка Docker-образу. Dependabot стежить за pip, npm,
GitHub Actions і базовим образом. Понад 300 тестів: unit та інтеграційні через ASGI-клієнт.

### Свідомі обмеження

- Rate limiter і стан діалогу бота (`MemoryStorage`) живуть у памʼяті процесу, тож API розраховане на одну
  репліку. Для масштабування потрібне Redis-сховище для обох.
- Міграції лише додають колонки й індекси. Перейменування чи зміна типів потребує Alembic.
- Платіжний шлюз тестовий. Реальний провайдер підключається новим адаптером `PaymentGateway`.
- На SQLite `SELECT … FOR UPDATE` нічого не блокує, тому гарантія від подвійних записів діє лише на PostgreSQL.

Деплой: [docs/RELEASE.md](docs/RELEASE.md). Чекліст: [docs/PROD_LAUNCH_CHECKLIST.md](docs/PROD_LAUNCH_CHECKLIST.md).
Історія змін: [CHANGELOG.md](CHANGELOG.md).

---

Pet project for a portfolio. Source shown for review; all rights reserved.
Пет-проєкт для портфоліо. Код відкритий для перегляду; усі права захищені.
