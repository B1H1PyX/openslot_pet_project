# Чеклист запуску OpenSlot у прод (≈ 30 хв)

Простими словами: що зробити на VPS, щоб сайт і боти запрацювали.
Деталі однієї команди: [`RELEASE.md`](RELEASE.md).

## Порядок кроків (не пропускайте)

1. **Клон + `.env`** — `cp .env.example .env`, заповніть секрети (таблиця нижче).
2. **Підйом** — `docker compose -f docker-compose.prod.yml up -d --build`.
3. **HTTPS** — Caddy/nginx на `127.0.0.1:8000`, сертифікат без попереджень.
4. **Адмін** — реєстрація з email з `ADMIN_EMAILS` → відкриється `/admin`.
5. **Бот підтримки** — `SUPPORT_BOT_TOKEN` + `SUPPORT_BOT_USERNAME` у `.env`, потім:
   `docker compose -f docker-compose.prod.yml up -d --force-recreate api bot`.
   У `/admin` статус підтримки має бути online.
6. **Smoke (ворота)** — `curl /health` + `/ready`, потім `python3 scripts/smoke.py https://ваш-домен`.
   Exit код має бути **0**. Будь-який fail = **стоп**, у прод не йдемо.
7. **Перші гроші** — власник «Я оплатив» → ви **підтверджуєте або відхиляєте з причиною**
   в `/admin/payments` (reject → причина + кнопка підтримки в `/app/billing`).

Клієнтські боти: власник вставляє токен BotFather **сам** у `/app/bot`. У `.env` їх не пишіть.

---

## Hard stop — не запускайте, якщо хоч одне не так

- [ ] `DEBUG=false`
- [ ] `SECRET_KEY` — випадковий ≥32 символів (не значення з `.env.example`)
- [ ] Postgres через compose; **не SQLite** (`POSTGRES_PASSWORD` обовʼязковий)
- [ ] `BASE_URL=https://ваш-домен` (публічний HTTPS, не http / localhost)
- [ ] `SUPPORT_BOT_TOKEN` + `SUPPORT_BOT_USERNAME` задані
- [ ] `ADMIN_EMAILS` — реальні оператори
- [ ] `PAYMENT_INSTRUCTIONS` — реальні реквізити
- [ ] **не** робіть `--scale api=2` / `--scale bot=2` (одна репліка api + один bot)
- [ ] `python3 scripts/smoke.py https://…` → exit **0**

Повний gate: [`RELEASE.md` § VPS smoke gate](RELEASE.md#vps-smoke-gate-фінальний-ac).

---

## Що написати в `.env` (копія з `.env.example`)

| Ключ | Що ставити |
|------|------------|
| `DEBUG` | **`false`** |
| `SECRET_KEY` | `python3 -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `POSTGRES_PASSWORD` | сильний пароль (без нього compose не стартує) |
| `BASE_URL` | `https://ваш-домен` |
| `ADMIN_EMAILS` | ваш email для `/admin` (кілька — через кому) |
| `SUPPORT_BOT_TOKEN` | токен з [@BotFather](https://t.me/BotFather) (бот **підтримки** платформи) |
| `SUPPORT_BOT_USERNAME` | username без `@` (напр. `OpenSlotSupport`) |
| `PAYMENT_INSTRUCTIONS` | IBAN / ФОП / призначення платежу |
| `CONTACT_EMAIL` | email підтримки |

Секретів у git немає: `.env` у gitignore. Нічого не вигадуйте з голови — генеруйте й беріть з BotFather.

**Тарифи для клієнтів:** головне — конструктор від 199 грн/міс. На `/pricing` **немає**
Start / «0 грн назавжди» (smoke це перевіряє).

Схема БД: на старті API (`create_all` + ADD COLUMN). Окремий Alembic для першого
деплою **не потрібен**.

---

## Домен і SSL

- [ ] A-запис домену на IP VPS
- [ ] HTTPS (Caddy сам візьме Let's Encrypt)
- [ ] HTTP → HTTPS
- [ ] Proxy передає `Host` і `X-Forwarded-Proto`
- [ ] `BASE_URL` збігається з тим, що бачать користувачі й Telegram

## База і бекапи

- [ ] Postgres на постійному диску (том `openslot_pgdata`)
- [ ] Не використовуєте пароль `bookbot` / порожній пароль
- [ ] Cron: `0 3 * * * cd /opt/openslot && ./scripts/backup_db.sh >> /var/log/openslot-backup.log 2>&1`
- [ ] Хоча б раз перевірили restore на тестову БД
- [ ] Фото послуг (`openslot_uploads`) теж у бекапі скрипта

## Telegram

- [ ] Бот підтримки: токен лише в `.env` на сервері
- [ ] У BotFather: імʼя, опис, команди
- [ ] Webhook: `BASE_URL` = публічний https; `/telegram/webhook/...` досяжний
- [ ] Рівно **один** процес `bot` (не `--scale bot=2`)
- [ ] Живий тест: `/start` у підтримці + тестовий tenant-бот у `/app/bot` + запис

## Процеси

- [ ] `api`, `bot`, `reminders`, `db`, `redis` — Up (`docker compose … ps`)
- [ ] Не використовуєте dev-compose (`--reload`, bind-mount) як прод
- [ ] Логи без повних токенів і паролів БД

## Адмін / оплата

- [ ] Вхід у `/admin` після реєстрації з `ADMIN_EMAILS`
- [ ] Підтвердження **і** відхилення з причиною в `/admin/payments`
- [ ] Trial і ліміти після оплати перевірені руками
- [ ] Є процедура: заміна токена бота, помилкова оплата, зміна плану

## Безпека (коротко)

- [ ] `.env`, дампи, логи, uploads — не в git
- [ ] Firewall: лише HTTP/HTTPS/SSH
- [ ] SSH по ключах
- [ ] Оновлення ОС/пакетів
- [ ] Session cookie за HTTPS (`DEBUG=false` → Secure)

## Відкат

- [ ] Записали SHA коміту перед деплоєм
- [ ] Бекап БД перед запуском
- [ ] Знаєте: `git checkout <sha>` + `docker compose -f docker-compose.prod.yml up -d --build`
- [ ] Можете швидко `stop bot` або зняти webhook

---

### Після першого запуску (не блокер сьогодні)

- Alembic baseline — перед складнішими змінами схеми / другим великим деплоєм
- RedisStorage для FSM — **до** кількох реплік `api`
- Шифрування tenant-токенів у БД (зараз plaintext at rest; логи вже маскуються)
