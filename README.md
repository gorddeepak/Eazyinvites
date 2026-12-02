# EazyInvites

EazyInvites is a full-stack accommodation booking platform for discovering,
listing, and reviewing unique stays. Guests can search by location, price, and
category, browse photo galleries and maps, check availability, and book dates.
Hosts manage properties, photos, amenities, pricing, blocked dates, and booking
requests. Mira, the built-in AI concierge, answers questions using live listing
and review data.

Production: https://eazyinvites.in

## Features

- Search and filter stays by location, country, price, and category
- Listing pages with galleries, amenities, maps, host details, and reviews
- Account signup, login, and logout with signed HTTP-only cookies
- Guest booking flow with availability checks and booking history
- Host dashboard for listings, booking requests, blocked dates, and pricing
- Property photo management through Cloudinary
- Review ratings and author-owned review editing
- Mira AI chat, listing description generation, and natural-language search

## Tech stack

- Frontend: React, Vite, React Router, Tailwind CSS, shadcn/Radix
- Backend: FastAPI, Pydantic, Uvicorn
- Database: MongoDB Atlas through PyMongo
- Auth: signed JWT cookies and PBKDF2 password hashes
- Images: Cloudinary
- Maps: MapLibre GL JS and MapTiler
- AI: Google Gemini

## Project structure

```text
backend/
  app/                  FastAPI application and API modules
  requirements.txt      Python runtime dependencies
frontend/
  public/               Brand assets, favicons, and static images
  src/                  React pages, components, and API client
  package.json          Frontend dependencies and scripts
```

## Local development

### Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

On Windows, activate the environment with
`.\.venv\Scripts\Activate.ps1`, then run:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Set the values in `backend/.env` before starting the API. At minimum, provide a
MongoDB connection string and an authentication secret. Provider keys enable
images, maps, and AI features.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

The Vite dev server runs at `http://localhost:5173` and proxies `/api` to the
local FastAPI server at `http://127.0.0.1:8000`.

For a production build:

```bash
npm run build
```

## Environment variables

Backend (`backend/.env`):

| Variable | Purpose |
| --- | --- |
| `ENVIRONMENT` | `development` or `production` |
| `ATLAS_DB_URL` | MongoDB connection string including the database name |
| `AUTH_JWT_SECRET` | Cookie signing secret, at least 32 characters |
| `AUTH_COOKIE_SECURE` | Development-only HTTPS cookie switch |
| `AUTH_ALLOWED_ORIGINS` | Comma-separated browser origins for CORS and auth |
| `CLOUD_NAME` | Cloudinary cloud name |
| `CLOUD_API_KEY` | Cloudinary API key |
| `CLOUD_API_SECRET` | Cloudinary API secret |
| `MAPTILER_API_KEY` | MapTiler browser key |
| `GEMINI_API_KEY` | Google Gemini API key |
| `GEMINI_MODEL` | Gemini model name |
| `GEMINI_TIMEOUT_SECONDS` | Gemini request timeout |

Frontend:

| Variable | Purpose |
| --- | --- |
| `VITE_API_URL` | Public FastAPI origin, without `/api` or a trailing slash |

Production must connect to the Atlas `homestay` database and use
`ENVIRONMENT=production`, secure cookies, and HTTPS origins in
`AUTH_ALLOWED_ORIGINS`.

## Deployment

Render configuration:

- API Web Service root: `backend`
- API build command: `pip install -r requirements.txt`
- API start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- API health check: `/api/health`
- Frontend Static Site root: `frontend`
- Frontend build command: `npm ci && npm run build`
- Frontend publish directory: `dist`
- SPA rewrite: `/*` to `/index.html`

Do not commit `.env` files or provider credentials. Supply secrets through the
Render environment settings.
