# Deploying TRINETRA AI (Railway Backend + Vercel Frontend + Neon PostgreSQL)

Your repo is pre-configured for **Railway** (`railway.json` + CPU-optimized `backend/Dockerfile`) and **Vercel** (`frontend/vercel.json`).

---

## Step 1 — Push Your Latest Code to GitHub
Commit and push this repository to GitHub (keep `.env` out of Git).

---

## Step 2 — Deploy the Backend on Railway
1. Go to https://railway.app → **New Project → Deploy from GitHub Repo** → select this repository.
2. Railway automatically reads `railway.json` and builds `backend/Dockerfile` with **CPU-only PyTorch** (`TORCH_CPU_ONLY=true`) and healthcheck `/api/health`.
3. In Railway **Variables**, add:
   ```env
   DEBUG=False
   REQUIRE_AUTH=True
   DJANGO_SECRET_KEY=<generate a strong 50+ char random string>
   DATABASE_URL=<your Neon PostgreSQL connection string>
   ALLOWED_HOSTS=<your-service>.up.railway.app
   CORS_ALLOWED_ORIGINS=https://<your-frontend>.vercel.app
   CSRF_TRUSTED_ORIGINS=https://<your-service>.up.railway.app,https://<your-frontend>.vercel.app
   AI_PERFORMANCE_PRESET=lite
   WEAPON_MODEL_PATH=ai_engine/models/weapons.pt
   WEAPON_CONFIDENCE_THRESHOLD=0.55
   ```
   *(Optional)* Add a **Redis** service in Railway and set `REDIS_URL=${{Redis.REDIS_URL}}` if scaling to multiple backend workers.
4. *(Recommended)* Under **Volumes**, mount:
   - `/app/backend/media` (so forensic alert snapshots persist across redeploys)
   - `/app/ai_engine/models` (so uploaded `weapons.pt` / `yolov8n-pose.pt` survive redeploys)
5. Under **Settings → Networking**, click **Generate Domain** and copy your HTTPS domain (`https://<your-service>.up.railway.app`).
6. Verify live health: open `https://<your-service>.up.railway.app/api/health`.

> **Note:** Railway runs `python manage.py migrate --noinput` automatically on startup. Your Neon DB already has `1` user account and `26/26` migrations applied — to add sample cameras later, run `python manage.py seed_db` once in Railway's shell or add real cameras in **Settings → Camera Feeds**.

---

## Step 3 — Deploy the Frontend on Vercel
1. Go to https://vercel.com → **Add New → Project** → import the same GitHub repository.
2. Set **Root Directory** to `frontend` (Framework: **Vite**).
3. Add these **Environment Variables**:
   ```env
   VITE_API_URL=https://<your-service>.up.railway.app/api/v1
   VITE_STREAM_URL=https://<your-service>.up.railway.app/api/v1/stream
   VITE_WS_URL=wss://<your-service>.up.railway.app/ws/surveillance/
   VITE_ENABLE_WEBSOCKET=true
   ```
4. Click **Deploy**. `frontend/vercel.json` handles SPA routing so `/dashboard`, `/pair/123456`, `/alerts`, and `/settings` all work on page refresh.

---

## Step 4 — Verify After Deploy
1. Open `https://<your-frontend>.vercel.app` and sign in.
2. Check **Settings → AI Models & System** — verify database shows `ONLINE (POSTGRESQL)` and upload `weapons.pt` once trained in Colab.
3. Click **Pair via QR** on Dashboard → scan with your phone → tap **Accept** (HTTPS enables the native browser camera permission popup immediately!).
4. You can keep editing locally anytime — pushing to `main` auto-redeploys both Railway and Vercel without touching your Neon database or mounted volumes.
