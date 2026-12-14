# OpenSlot frontend (SPA v1 — `/app` strangler)

Vite + React + TypeScript. **Бойовий mount:** кабінет `/app/*` + auth shells.
Jinja `/app` лишається live до cutover. Публічний `/b` і `/admin` — **поза** SPA v1.

## Вимоги

- Backend на `http://127.0.0.1:8000` (session cookie `bookbot_session`, **httpOnly**)
- Node 20+

## Dev

```bash
# термінал 1 — API
cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000

# термінал 2 — React
cd frontend && npm install && npm run dev
```

Відкрийте http://127.0.0.1:5173/app  
Vite proxy: `/api` → `:8000` (cookies same-site через proxy).

## Auth

- `POST /api/auth/login|register|logout`, `GET /api/auth/me`
- Сесія лише в httpOnly cookie — **не** зберігайте токени в `localStorage`
- `/api/auth/me` віддає `business_id` + `role` (`owner|admin|staff`)

## Cabinet JSON (фаза 2–3)

- `GET /api/cabinet/home` — activation next-step + `public_url`
- `GET|POST /api/cabinet/services` — список / створення послуг (CSRF на POST)
- `GET /api/cabinet/appointments` — найближчі записи
- Усі відповіді несуть `business_id` + `role` (`MemberRole`); сесія httpOnly

## Appointments-only

Навігація SPA: огляд, записи, послуги, розклад, клієнти, бот, підписка.
Немає shop/HoReCa пунктів.

## Build (stub для compose)

```bash
npm run build   # → dist/
```

Пізніше (фаза 6 cutover): FastAPI віддає `frontend/dist` для `/app/*`.
Див. коментар у кореневому `docker-compose.yml` і `docs/SPA_CUTOVER.md`.

## Live demo build (GitHub Pages)

```bash
npm run dev:demo     # http://127.0.0.1:5173/openslot_pet_project/demo/ — no backend needed
npm run build:demo   # → dist-demo/, base /openslot_pet_project/demo/ (override with DEMO_BASE)
```

`--mode demo` loads `.env.demo` (`VITE_DEMO=1`): `api()` sends requests to the in-browser mock in
`src/demo/` instead of the server, and the router adds `/pay/:orderId` and `/b/:slug`. Production
`npm run build` never includes it; `npm run check:bundle` proves that on `dist/`.
