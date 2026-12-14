# OpenSlot — реліз на VPS за одну команду

Простими словами: клон → `.env` → `docker compose … up` → HTTPS → адмін → smoke.
Якщо smoke червоний — **стоп**, у прод не йдемо.
Детальний чеклист: [`PROD_LAUNCH_CHECKLIST.md`](PROD_LAUNCH_CHECKLIST.md).

**Не пропонуємо** Start / «0 грн назавжди» на публічній `/pricing` (головне — конструктор від 199 грн/міс).

## 0. Що потрібно

- VPS (Ubuntu 22.04+), Docker Engine + Compose plugin
- Домен з A-записом на IP сервера
- Акаунт [@BotFather](https://t.me/BotFather): токен **бота підтримки** + пізніше токени клієнтських ботів

## 1. Клон і `.env`

```bash
git clone https://github.com/B1H1PyX/openslot_pet_project.git /opt/openslot
cd /opt/openslot
cp .env.example .env
```

Згенеруйте секрети:

```bash
python3 -c "import secrets; print('SECRET_KEY=' + secrets.token_urlsafe(48))"
python3 -c "import secrets; print('POSTGRES_PASSWORD=' + secrets.token_urlsafe(24))"
```

У `.env` обовʼязково виставте:

| Ключ | Що писати |
|------|-----------|
| `DEBUG` | **`false`** |
| `SECRET_KEY` | згенерований рядок 32+ символів |
| `BASE_URL` | `https://ваш-домен` (саме https) |
| `POSTGRES_PASSWORD` | сильний пароль (compose **не стартує** без нього) |
| `POSTGRES_USER` / `POSTGRES_DB` | за бажанням; дефолт `openslot` |
| `ADMIN_EMAILS` | ваш робочий email (через кому, якщо кілька) |
| `PAYMENT_INSTRUCTIONS` | реальні реквізити для **ручної** оплати |
| `SUPPORT_BOT_TOKEN` | токен бота підтримки з BotFather |
| `SUPPORT_BOT_USERNAME` | username без `@` (напр. `OpenSlotSupport`) |
| `SUPPORT_BOT_WEBHOOK_SECRET` | опційно; якщо порожньо — похідний від токена |
| `CONTACT_EMAIL` | email підтримки |

> **Postgres обовʼязковий.** SQLite у проді не використовується: `docker-compose.prod.yml` сам підставляє `DATABASE_URL` на контейнер `db`.
>
> **Секретів у репозиторії немає:** `.env` у gitignore; у `.env.example` і compose — лише плейсхолдери.

## 2. Одна команда підйому

```bash
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps
```

Піднімаються: `db` (Postgres), `redis`, `api` (лише `127.0.0.1:8000`), `bot` (supervisor: бот підтримки + клієнтські боти), `reminders` (нагадування в Telegram).
Томи: `openslot_pgdata`, `openslot_uploads` (стабільні імена для бекапів).

Перевірте всі сервіси Up: `docker compose -f docker-compose.prod.yml ps` — має бути **reminders** (не лише api/bot).

Схема БД створюється на старті API — окремий Alembic-крок не потрібен (ідемпотентний `create_all` + ADD COLUMN).
Публічні тарифи — конструктор (`/pricing`, `/app/billing/builder`); Basic/Pro/Plus — готові збірки (не головна пропозиція).
Маркетинг: `/migrate` — ручний переїзд за вечір. Веб-запис: Telegram reminder opt-in на сторінці успіху (потрібен активний бот у кабінеті).

## 3. Caddy (HTTPS)

`/etc/caddy/Caddyfile`:

```
ваш-домен {
    reverse_proxy 127.0.0.1:8000
}
```

```bash
sudo systemctl reload caddy
```

Caddy сам візьме Let's Encrypt. Для nginx не забудьте `X-Forwarded-Proto`.

## 4. Адмін і боти

1. Відкрийте `https://ваш-домен/auth/register` з email з `ADMIN_EMAILS` → після входу буде `/admin`.
2. Вставте **`SUPPORT_BOT_TOKEN`** (і username) у `.env`, перезапустіть bot/api:
   ```bash
   docker compose -f docker-compose.prod.yml up -d --force-recreate api bot
   ```
   Статус підтримки — у `/admin` (online / offline).
3. **Клієнтські (tenant) боти:** власник бізнесу вставляє токен BotFather у кабінеті `/app/bot`. Нічого на сервері руками не запускають — OpenSlot сам ставить webhook на `{BASE_URL}/telegram/webhook/{bot_id}`.

## 5. Перевірка здоровʼя (smoke)

```bash
curl -s https://ваш-домен/health   # {"status":"ok"}
curl -s https://ваш-домен/ready    # {"status":"ready","database":"ok"}
python3 scripts/smoke.py https://ваш-домен
echo $?   # має бути 0; будь-який fail → exit 1 (hard stop)
```

`scripts/smoke.py` бʼє публічні сторінки (`/`, `/pricing`, `/use-cases`, `/use-cases/masters`, `/use-cases/shops`, `/about`, `/contacts`, `/migrate`, auth) + `/health` + `/ready` (JSON ok/ready), перевіряє `/pricing` без Start forever / «назавжди», shops «скоро» на `/` і `/use-cases/shops`, і нагадує перевірити підтримку онлайн (`SUPPORT_BOT_*`).

Локально (після `up`): `python3 scripts/smoke.py http://127.0.0.1:8000` — знову `echo $?` = **0**.

### VPS smoke gate (фінальний AC)

**Hard stop — не йти далі, якщо хоч одне не так:**

- [ ] `DEBUG=false`
- [ ] `SECRET_KEY` ≥32 random (не значення з `.env.example`)
- [ ] Postgres через compose (`POSTGRES_PASSWORD` обовʼязковий); **не SQLite**
- [ ] `BASE_URL=https://…` (публічний HTTPS origin, не http/localhost)
- [ ] `SUPPORT_BOT_TOKEN` + `SUPPORT_BOT_USERNAME` задані
- [ ] `ADMIN_EMAILS` — реальні оператори
- [ ] **не** `--scale api=2` / `--scale bot=2` (одна репліка api + один supervisor bot)
- [ ] Схема: окремий Alembic **не потрібен** (`create_all` + ADD COLUMN на старті API)

**Кроки 1–7 (як у QA / PROD_LAUNCH_CHECKLIST):**

1. Clone + `.env` з `.env.example` (секрети лише на сервері).
2. `docker compose -f docker-compose.prod.yml up -d --build`.
3. Caddy/nginx → `127.0.0.1:8000`, TLS ok.
4. Реєстрація адміна з `ADMIN_EMAILS` → `/admin`.
5. Боти: platform `SUPPORT_BOT_*` у `.env` (recreate `api`/`bot`); tenant-токени лише в `/app/bot`.
6. `curl /health` + `/ready`; `python3 scripts/smoke.py https://…`.
7. Перша «оплата»: manual «Я оплатив» → confirm у `/admin/payments`.

**Регресії, які мають бути зелені / перевірені руками:**

| Перевірка | Очікування |
|---|---|
| Support CTA | Лінк підтримки на `/contacts` і в маркетингу береться з admin/`SUPPORT_BOT_*` (online у `/admin`). |
| Webhook 403 | `/telegram/webhook/{id}` і `/telegram/webhook/support` без валідного secret → **403** (fail-closed). |
| Inactive 404 | Публічний запис `/b/<slug>` для `is_active=false` → **404** (GET і POST). |
| T-Price-13 | Legacy assemble **не** затирає `builder_config` / `pending_builder_config` (зміна плану лише в `/app/billing/builder`). |
| Pricing | `/pricing` **без** колонки/копії Start forever / «0 грн назавжди»; floor `min_price_uah` ≥ 199. |
| E2E masters | `/use-cases/masters` CTA готовий (signup); shops/cafes/restaurants — «скоро». Реєстрація → послуга → бот → `/start` → запис. |
| Tenant admin | Власник tenant **не** заходить у `/admin/*` → **403**. |
| Tokens HTML | У HTML відповідях **немає** plaintext bot token. |
| Pending reject | Відхилення pending-оплати в `/admin/payments` працює коректно. |
| GTM `/` | На `/` masters CTA готовий; view-source **без** ready CTA для shop/HoReCa; shops — «скоро». |
| `/migrate` + opt-in | `/migrate` 200; після веб-запису з ботом — Telegram reminder opt-in на success; `reminders` сервіс Up. |
| Smoke exit | `python3 scripts/smoke.py https://…` → exit **0**; fail → не йти в прод. |
| Backup | Cron на `scripts/backup_db.sh` (див. чеклист §7). |


### Follow-up після smoke (не блокер першого запуску)

- [ ] **Alembic baseline** — перед другим деплоєм / scale зафіксувати міграції замість лише `create_all`
- [ ] **RedisStorage** для FSM — обовʼязково **до** `api>1` (кілька реплік API)
- [ ] **Envelope encryption** для токенів at rest (tenant bot tokens у БД)

## 6. Оплата на старті — ручна (без LiqPay)

За замовчуванням `ACQUIRING_PROVIDER=manual`, `ACQUIRING_ENABLED=false`.

1. У `.env` / `/admin` пропишіть `PAYMENT_INSTRUCTIONS` (IBAN, ФОП, призначення).
2. Власник у кабінеті → **Підписка** → «Я оплатив».
3. Ви підтверджуєте в **`/admin/payments`**.

LiqPay / Mono можна ввімкнути пізніше в `/admin/acquiring` — для першого запуску не потрібно.

## 7. Чеклист перших замовлень / записів

- [ ] `DEBUG=false`, HTTPS відкривається без попереджень сертифіката
- [ ] `/health` і `/ready` = ok; `smoke.py` зелений
- [ ] Адмін увійшов у `/admin`
- [ ] `SUPPORT_BOT_TOKEN` вставлено; лінк підтримки на `/contacts` відкриває Telegram
- [ ] Тестовий бізнес: реєстрація → послуга/товар → токен у `/app/bot` → `/start` у боті
- [ ] Публічний запис `/b/<slug>` або замовлення з каталогу проходить end-to-end
- [ ] `/migrate` відкривається (hero «Переїзд за вечір»); copy простий, без обіцянки автоімпорту
- [ ] Reminder opt-in: веб-запис → success → кнопка «Підключити нагадування в Telegram» (trial/Basic+ **і** активний бот у `/app/bot`); без бота — лише підказка
- [ ] `reminders` Up у `docker compose … ps` (воркер `python -m app.workers.reminders`)
- [ ] Власник отримав сповіщення в Telegram (якщо привʼязав owner chat)
- [ ] Тестова «оплата»: pending у `/admin/payments` → підтвердження → план активний
- [ ] Cron бекапу (скрипт у репо): `0 3 * * * cd /opt/openslot && ./scripts/backup_db.sh >> /var/log/openslot-backup.log 2>&1` → `/var/backups/openslot/`

## Швидкий відкат

```bash
cd /opt/openslot
git log --oneline -5
git checkout <попередній-sha>
docker compose -f docker-compose.prod.yml up -d --build
# зупинити бота: docker compose -f docker-compose.prod.yml stop bot
```

---

_Пакет one-command VPS: `docs/RELEASE.md` + `docker-compose.prod.yml` + `.env.example` (`SUPPORT_BOT_*`, `POSTGRES_*`) + `scripts/smoke.py`._
