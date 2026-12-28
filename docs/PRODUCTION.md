# TRINETRA AI — Production Deployment Guide

## 1. Environment Configuration
1. Copy `.env.example` to `.env` and set strong values:
   - `DEBUG=False`
   - `REQUIRE_AUTH=True`
   - `DJANGO_SECRET_KEY=<generate 50+ random characters>`
   - `POSTGRES_PASSWORD=<strong password>`
   - `ALLOWED_HOSTS=your-domain.com,localhost,127.0.0.1`
   - `CORS_ALLOWED_ORIGINS=https://your-domain.com`
2. Copy `frontend/.env.example` to `frontend/.env` for local Vite dev.

## 2. Full Stack Docker Deployment (PostgreSQL + Redis + Daphne ASGI + Nginx)
```bash
docker compose up -d --build
```
- Web UI: `http://localhost` (proxying `/api/`, `/media/`, `/ws/` to Daphne)
- Backend API: `http://localhost:8000/api/health`
- First visit redirects to `/login` -> **Admin Setup** creates the initial Administrator account (`is_staff=True`, `is_superuser=True`).

## 3. Local Development (Without Docker)
### Backend
```bash
cd backend
python manage.py migrate
python manage.py seed_db   # optional initial camera catalog
python run.py              # Daphne ASGI server (HTTP + WebSockets)
```
### Frontend
```bash
cd frontend
npm install
npm run dev
```

## 4. Connecting Real CCTV / RTSP / IP Cameras
1. Sign in as Administrator and navigate to **Settings → Camera Feeds**.
2. Add or configure a camera with a real `Stream Source URL`:
   - RTSP IP Camera: `rtsp://username:password@192.168.1.50:554/stream1`
   - HTTP MJPEG Camera: `http://192.168.1.51:8080/video`
   - Local USB / Integrated Webcam: `0`
3. Each AI-triggered alert saves a real JPEG forensic snapshot under `backend/media/snapshots/<alert_id>.jpg` and serves it in **Alerts → Dossier**.

## 5. Exporting Real Forensic Reports
Navigate to **Reports → View Report** and export:
- **CSV** (`?format=csv`) — spreadsheet-ready full alert dataset
- **JSON** (`?format=json`) — machine-readable archive
- **PDF** (`?format=pdf`) — multi-page formatted forensic report generated server-side

## 6. Automated Verification
```bash
python backend/manage.py check
python -m unittest discover -s tests -v
cd frontend && npm run lint && npm test
```
