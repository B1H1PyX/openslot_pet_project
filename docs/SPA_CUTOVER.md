# SPA cutover (фаза 4+6) — React кабінет записів

## Що віддає FastAPI

Після `npm run build` у `frontend/`:

| Шлях | Хто |
|------|-----|
| `/app`, `/app/services`, `/app/appointments`, `/app/schedule`, `/app/bot`, `/app/billing` | React (`frontend/dist`) |
| `/auth/login`, `/auth/register` | React |
| `/assets/*` | Vite build (`base: '/'`) |
| `/app/customers`, `/app/settings`, `/app/products`, `/app/crm`, `/app/bot-builder`, `/app/billing/builder`, … | Jinja (ще не в SPA v1) |
| `/`, маркетинг, `/b/*`, `/admin/*`, `/static`, `/m/*` | Jinja |

Кабінет на повну ширину main-pane: `.app-main { width:100% }` + `.stack { max-width: none }` (без колонки 720px).

## Локально / tunnel

```bash
cd frontend && npm run build
# uvicorn --reload на 127.0.0.1:8000
```

Відкрити: `/auth/login` → `/app`.  
`frontend/dist` у `.gitignore` — білд потрібен на хості з uvicorn.
