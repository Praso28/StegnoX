# StegnoX

[![CI](https://github.com/Praso28/StegnoX/actions/workflows/ci.yml/badge.svg)](https://github.com/Praso28/StegnoX/actions/workflows/ci.yml)

StegnoX hides messages in images and finds hidden data in them. It started as a personal CTF helper and now ships as a web app (React + Flask) with a job queue, plus a Tkinter desktop app.

**Live demo:** _coming soon (Render free tier)_

## Features

**Find hidden data**
- LSB extraction (RGB, row order) and pixel parity extraction, both stop at the `####` terminator
- Metadata: format, PNG text chunks, comments, EXIF
- Statistical detectors: DCT coefficient analysis, bit plane entropy, histogram pairs of values

**Hide data**
- LSB, parity bit and PNG text chunk (`comment`) encoding. Output is always lossless PNG.

**Web app**
- Accounts with JWT auth, per-user jobs and images
- One-off analysis, or queued jobs processed by a background worker
- Upload checks by content (not extension), 16 MB limit, 40 megapixel limit
- Security headers, rate limiting, CORS control

## Quick start

Requirements: Python 3.11+, Node 20.19+.

```bash
pip install -r requirements-dev.txt
cd frontend && npm ci && npm run build && cd ..
python main.py --mode web          # http://127.0.0.1:5000 (API and built UI)
```

For frontend work, run the API with `python main.py --mode web` and the UI with `cd frontend && npm run dev` (http://localhost:5173, `/api` is proxied to Flask).

Desktop app:

```bash
pip install -r requirements-desktop.txt
python main.py --mode desktop
```

## Run with Docker

One image contains the API, the built UI and the job worker.

```bash
export SECRET_KEY=$(openssl rand -hex 32)
docker compose up --build          # http://localhost:8000
```

Images are also published to `ghcr.io/praso28/stegnox` on every push to `main`.

## Deploy to Render (free)

1. Sign in at [render.com](https://render.com) with GitHub.
2. New → Blueprint → pick this repository. Render reads `render.yaml`, generates `SECRET_KEY` and builds the Dockerfile.
3. Optional: set `ADMIN_USERNAMES` to your username before you register, to get the admin role.

The free plan sleeps after 15 minutes without traffic (the first request then takes about a minute) and has no persistent disk, so accounts and results reset on each deploy or restart.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `FLASK_CONFIG` | `development` | `development`, `testing` or `production` |
| `SECRET_KEY` | random per start | Signs sessions and JWTs. **Required** in production |
| `JWT_SECRET_KEY` | `SECRET_KEY` | Separate JWT key, if wanted |
| `JWT_EXPIRES_HOURS` | `12` | Token lifetime |
| `STEGNOX_DATA_DIR` | `./data` | Users, uploads, results and queue |
| `RUN_WORKER` | `true` | Process queued jobs inside the web process |
| `ADMIN_USERNAMES` | empty | Comma separated usernames that register as admins |
| `CORS_ORIGINS` | `*` | Comma separated allowed origins for `/api/*` |
| `PROXY_COUNT` | `0` | Number of trusted reverse proxies (`1` on Render) |
| `RATE_LIMIT` | `100` (`200` in production) | Requests per hour per IP and per user on rate limited routes |
| `REDIS_URL` | empty | Optional Redis cache |
| `PORT` | `8000` in Docker | Listen port |

## API

All routes are under `/api/v1`. Send `Authorization: Bearer <token>` except for register, login, health and methods.

| Method | Path | Description |
| --- | --- | --- |
| GET | `/health` | Liveness check |
| POST | `/auth/register` | `{username, email, password}` → `{user, token}` |
| POST | `/auth/login` | `{username, password}` → `{user, token}` |
| GET | `/auth/me` | Current user |
| GET | `/analysis/methods` | Accepted analysis and encoding methods |
| POST | `/analysis/analyze` | Form: `file`, `methods` (`all` or comma list) |
| POST | `/analysis/encode` | Form: `file`, `message`, `method` → `filename` |
| GET | `/analysis/images/<filename>` | Download an image you encoded |
| POST | `/jobs` | Form: `file`, `priority` (`low`, `normal`, `high`) |
| GET | `/jobs` | Your jobs. Query: `status`, `limit` (max 100), `offset` |
| GET | `/jobs/<id>` | Job with results once completed |
| DELETE | `/jobs/<id>` | Cancel a pending job |
| GET | `/admin/metrics`, `/admin/queue` | Admin only |

Responses look like `{"success": true, "data": ..., "message": "..."}`.

## Project layout

```
backend/    Flask API (app factory in backend/app.py, gunicorn entry backend/wsgi.py)
engine/     Steganography engine (numpy, no OpenCV needed)
jobqueue/   File-backed priority job queue and worker (python -m jobqueue.worker)
storage/    Results and image storage
frontend/   React + Vite web UI
desktop/    Tkinter desktop app
examples/   Command line scripts for the engine and queue
tests/      pytest suite
```

The job queue is a JSON file protected by a file lock, so the web process and any extra worker processes (`python -m jobqueue.worker --data-dir data`) can share one data directory.

## Development

```bash
ruff check .
pytest
```

## License

MIT
