# Soft-tg-Market — Telegram Premium & Stars

**Veb-sayt:** xaridor username yozib, **Telegram Premium** (3/6/12 oy) yoki **⭐ Stars** uchun Click/Payme orqali so'mda to'laydi.
**Bot:** buyurtma holatini ko'rsatadi va tayyor bo'lganda xabar beradi. Egasi biznesni bot va Mini App'dan boshqaradi.
Telegram ichida TON/Stars/balans bilan sotish kodi saqlangan, lekin standart holatda **o'chiq** (sababi: `ISH_REJASI.md` §24).

- **Backend:** Python 3.13 · FastAPI · aiogram 3 · SQLAlchemy 2 (async) · PostgreSQL · Redis
- **Sayt va Mini App:** Next.js 16 · React 19 · Tailwind 4 · TON Connect · Recharts
- **Deploy:** Docker'siz — systemd + Nginx (`deploy/`)
- To'liq reja, arxitektura va diagrammalar: [`ISH_REJASI.md`](ISH_REJASI.md)

## Mahalliy ishga tushirish (ishlab chiqish)

Kerak: Python 3.13 + [uv](https://docs.astral.sh/uv/), Node 22+ + pnpm, PostgreSQL 16+, Redis 7.

```bash
cd backend
cp .env.example .env        # BOT_TOKEN (TEST bot), OWNER_TELEGRAM_ID, ENCRYPTION_KEY ... ni to'ldiring
uv sync
uv run python -m app.cli gen-keys          # APP_SECRET_KEY / ENCRYPTION_KEY / WEBHOOK_SECRET
createdb premium && createdb premium_test  # (role: premium/premium yoki .env dagi DATABASE_URL)
make migrate && make seed                  # jadval + demo kurslar/narxlar (faqat dev!)

# 4 ta terminal (yoki 4 ta jarayon):
make dev-api      # http://localhost:8000  (/api/docs)
make dev-worker   # TON kuzatuvchi, yetkazish, xabarlar, statistika ...  (DEV_MOCK_PROVIDER=true bo'lsa Fragment o'rniga mock)
make dev-bot      # botni long-polling bilan ishga tushiradi (domen kerak emas)
make dev-web      # http://localhost:3000  (sayt; Mini App: /app)
```

Mini App'ni Telegram'siz brauzerda ochish uchun: `uv run python -m app.cli dev-mock` chiqargan satrni brauzer konsolida
`localStorage.setItem("devInitData", "<satr>")` bilan saqlang (faqat `NODE_ENV!=production`).

```bash
make test    # 125 ta backend test (haqiqiy PostgreSQL + Redis kerak: premium_test bazasi)
make lint    # ruff + mypy + eslint + tsc
make e2e     # brauzer E2E (Playwright), api+worker+web ishlab turganda
```

## Production (Ubuntu 24.04, Dockersiz)

1. DNS: `A` yozuv → server IP. 2. `deploy/scripts/bootstrap_server.sh` (root) — PostgreSQL, Redis, Nginx, TLS, systemd.
3. `/etc/premium/backend.env` ni to'ldiring — `BOT_TOKEN`ni **faqat serverda** kiriting (maxfiy kalitlar avtomatik yaratiladi).
4. `sudo -u premium deploy/scripts/deploy.sh` — migratsiya, webhook, build, restart (joriy branch; boshqasi: `BRANCH=...`).
5. `python -m app.cli wallet generate` — hot wallet **serverda** yaratiladi; 24 so'zni qog'ozga yozing.
6. BotFather: Mini App URL = `https://<domen>/app`, Menu Button avtomatik o'rnatiladi.
7. Karta to'lovi: Click/Payme kalitlari va webhook manzillari — `ISH_REJASI.md` §24.4.

Batafsil: `ISH_REJASI.md` §16, §22 va §24.

## Muhim xavfsizlik qoidalari

- Bot tokeni, hamyon seed iborasi, Fragment cookie'lari hech qachon git/chatga tushmaydi (`.env`, shifrlangan fayl, admin panel).
- Pul faqat `.env` dagi `ADMIN_TON_ADDRESS` ga yechiladi; yechish faqat `owner` roli uchun.
- `DEV_MOCK_PROVIDER` production'da yoqilsa ilova ishga tushmaydi.
