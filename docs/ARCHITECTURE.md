# ADR: Multi-tenant архітектура OpenSlot

**Статус:** прийнято (відповідає гілці `dev`)  
**Контекст:** SaaS (FastAPI + aiogram 3 + Postgres), tenant = `Business`, 1 business ↔ 1 bot.

## Рішення

**Один спільний Postgres. Спільний API-процес. Спільний bot supervisor.**  
Не робимо окремий контейнер/БД на кожного бота.

| Шар | Як зараз |
|-----|----------|
| Дані | Одна БД; усі таблиці з `business_id` (або FK через business) |
| API | Один FastAPI (`uvicorn` / `api` у compose) |
| Боти | Один супервізор (`app.bot.run`) або embed-polling у API; webhook: `POST /telegram/webhook/{bot_id}` |
| Маршрутизація | Tenant визначається по `bot_id` → `bots.business_id`, не по окремому хосту |

### Чому так

1. **Вартість** — сотні ботів на одному VPS дешевше за N× Postgres + N× контейнерів.
2. **Ops** — один деплой, один бекап (`pg_dump`), один health/ready, спільні логи.
3. **Webhook routing** — Telegram шле на `{BASE_URL}/telegram/webhook/{bot_id}`; секрет у `bots.webhook_secret` (`X-Telegram-Bot-Api-Secret-Token`). Окремий воркер на tenant не потрібен.
4. **Уже в коді на `dev`** — `telegram_admin.validate_bot_token` / `set_webhook_for_bot`, `bot/run.py` (multi-tenant dispatcher + polling supervisor + webhook reconcile), scoping по `business_id` у кабінеті/публічці/CRM.

### Відхилені альтернативи

| Альтернатива | Чому ні (зараз) |
|--------------|-----------------|
| Контейнер на бота | Дорого, повільний провізінг, складна оркестрація |
| БД на бота | Неможливо масштабувати адмінку/тарифи/реферали; дубль схеми |
| Окремий процес на бота без спільного супервізора | Той самий ops-кошт без ізоляції даних |

## Потік auto-provision бота

Власник **нічого не запускає**. Лише токен з @BotFather у `/app/bot`.

```
1. POST /app/bot  — власник вставляє token
2. getMe          — validate_bot_token(); зберегти username; відхилити сміття
3. UPSERT Bot     — bots.token, bots.business_id (1:1), згенерувати webhook_secret
4a. Якщо BASE_URL публічний https
      → setWebhook({BASE_URL}/telegram/webhook/{bot_id}, secret_token=webhook_secret)
      → webhook_mode=true; оновлення обслуговує API
4b. Інакше (локально / непублічний BASE_URL)
      → deleteWebhook (якщо був)
      → EMBED_BOT_POLLING=true: long-poll усередині uvicorn
      → або окремий `python -m app.bot.run` (compose: EMBED_BOT_POLLING=false на api)
5. Супервізор (webhook-режим): раз на ~5 хв reconcile setWebhook для активних ботів
```

Маскування токенів у логах: `123456:***`. Deep-link `/start <slug>` — fallback; основний шлях — бот уже привʼязаний до business.

## Масштабування (без зміни моделі tenant)

Порядок зростання:

1. **Redis FSM** (aiogram storage) — shared state між репліками API; зараз FSM може бути in-memory.
2. **Кілька реплік API** за reverse proxy — webhook idempotent по `bot_id`; sticky sessions не потрібні для webhook.
3. **Один Postgres** — connection pool; індекси по `business_id` (уже є на appointments тощо).
4. **Ізоляція даних у запиті:**
   - **короткий шлях:** жорсткий `WHERE business_id = :current` у всіх сервісах кабінету (як зараз);
   - **посилення:** Postgres RLS (`SET LOCAL app.business_id`) для defense-in-depth.
5. Окремі воркери: `reminders`, (майбутнє) імпорт каталогу, CRM outbound — черга в Redis, та сама БД.

**Не** дробити БД і **не** плодити контейнери ботів як дефолт.

## Коли per-bot ізоляція МАЄ сенс

Лише для **регульованого enterprise** (медичні мережі, банки, вимоги до окремого контуру / SOC2 customer isolation / окремий DPA на дані):

- окремий Postgres **pool / schema / instance** на контракт Business (тариф Business+, індивідуально);
- опційно окремий API-пул з network policy;
- **не** дефолт для Start/Basic/Pro/Plus і не для звичайних майстрів/кафе/магазинів.

Це майбутній dedicated pool, підключається адміном під конкретний бізнес — не змінює архітектуру для решти tenantʼів.

## Можливості admin-платформи (потрібні / частково є)

Уже на `dev` (`/admin`, шаблони `admin_*.html`):

| Розділ | Призначення |
|--------|-------------|
| Home | KPI: бізнеси, активні боти, користувачі, pending оплати, revenue, trials |
| Payments | Підтвердження ручних оплат (`Я оплатив` → confirm) |
| Businesses + detail | Пошук slug/email/plan; activate; план/статус; бот з MASKED токеном; force disconnect; counts товарів/записів; прості toggles CRM/channel gate |
| Users | Список, toggle активності |
| Tariffs | Ціни планів, ліміти, доплати каналів/аддонів |
| Acquiring | Режим еквайрингу: ручний / LiqPay / Mono |
| Settings | Платформенні налаштування |

**Gap — feature flags:** окремої таблиці/сервісу `feature_flags` ще немає. На деталі бізнесу є лише прості toggles наявних полів (`crm_enabled`, `require_channel_sub`, `is_active`). Повноцінні flags на `business_id` (з override плану) — майбутня задача.

**Добити / додати для продакшену multi-tenant:**

- статус ботів: last_error, getWebhookInfo, force re-setWebhook (disconnect уже є);
- impersonate / «увійти як власник» (audit log);
- soft-suspend бізнесу (блокує webhook + кабінет, дані лишаються);
- аудит адмін-дій (хто підтвердив оплату / змінив тариф);
- feature flags на business_id (див. gap вище);
- алерти: failed setWebhook, expired trial без конверсії, spike 5xx;
- бекап/restore runbook у UI або чіткий cron (скрипт уже є).

Доступ: email ∈ `ADMIN_EMAILS`.

## Вимоги безпеки

Обовʼязкові:

1. **`webhook_secret` обовʼязковий** для кожного бота в webhook-режимі; відхиляти update без валідного `X-Telegram-Bot-Api-Secret-Token`.
2. Токен бота: лише в БД, ніколи повністю в логах/Sentry; ротація = новий paste → getMe → новий secret → setWebhook.
3. `DEBUG=false` → сильний `SECRET_KEY`, Secure session cookie, лише HTTPS `BASE_URL`.
4. Усі кабінетні запити scoped по `business_id` члена; адмін — окремий gate.
5. Rate limit логіну (вже: 10 / 5 хв на IP+email); розширити на webhook abuse / public booking spam.
6. Uploads (фото послуг/товарів): тип/розмір, без виконання; окремий volume, не в git.
7. Секрети лише в `.env` / secrets store; `POSTGRES_PASSWORD` не дефолтний.
8. Бекапи щодня + ретеншн ≥14 днів; тест restore.
9. CRM/outbound webhooks власника — SSRF-фільтр (no link-local / metadata IPs).
10. Мінімум прав DB-юзера застосунку (без SUPERUSER); RLS — коли зʼявляться репліки/більше рук у коді.

## Наслідки

- Деплой = один `docker-compose.prod.yml` (api, db, redis, bot, reminders).
- Новий клієнт = рядок у `businesses` + опційно `bots` після paste токена; нуль інфраструктурних тікетів.
- Горизонталь API — так; горизонталь «по боту» — ні, і не планується як default.
