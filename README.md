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

### Database setup and tests

Use Python 3.12 or newer and Node.js 22.13 or newer. Include the database
name in the MongoDB URI. Startup creates unique indexes for usernames,
guest request IDs and new reviews. Resolve duplicate usernames before
rollout. Existing reviews without a listing ID can remain unchanged.

From `backend`, with the intended database configured and application
writers stopped, run the following before serving booking requests.

```bash
python -m scripts.backfill_availability_guards --offline
```

The command builds the unique night index and checks existing stays and
blocks. Resolve any reported overlaps and run it again. Never force the
completion marker. Check /api/health/ready for booking readiness. The
existing /api/health endpoint checks database connectivity only. Run guard
reconciliation only while booking writes are stopped.

For regression tests, start MongoDB on 127.0.0.1:27017, install
requirements-dev.txt in the backend virtual environment and run
python -m pytest -q from backend. The suite uses an isolated temporary
database and fake provider credentials. Run `ruff check --select E9,F app scripts tests`
for lint checks. From `frontend`, run `npm ci`, `npm run lint`, `npm test` and
`npm run build`. Install Chromium once with `npx playwright install chromium`,
then run `npm run test:browser`. This serves the built frontend on loopback
port 4293 with mocked API responses and a fixed clock.

### Booking and listing behavior

- The business date follows India time. Guest requests allow up to 366 nights.
  Manual blocks allow up to 3,660 nights. Checkout day is available to the next stay.
- Reuse the same `request_id` for retries of one guest request. Reusing it with
  different booking details returns a conflict. Older clients may omit the ID.
- Hosts must resolve pending requests and active or upcoming stays before
  removing a listing. Booking history keeps a listing archived and readable
  from the host dashboard. A listing with no bookings is deleted permanently.
- Community reviews allow one review per signed-in non-owner per listing.
  A completed booking is not required.
- New Cloudinary attachments need a matching upload by the same account.
  Existing photos without a trusted upload record are retained at the provider.
  Changes to photos on existing listings are saved immediately.

### Implementation notes

- Confirmations and manual blocks claim every occupied night through one
  unique MongoDB index. Pending requests do not reserve dates. A retry can
  reuse a guard only for the same resource and nights. Cancellation changes
  the booking status before releasing its guard.
- The calendar checks the visible months and the selected stay together.
  A search result can go stale, so the API checks availability again when
  the guest submits and when the host confirms.
- Older listings may store a single cover photo or omit amenity data.
  Keep the cover when converting to a gallery. Missing amenities mean the
  host has not provided details. Keep the editor keys in sync with
  `backend/app/amenities.py` and categories with `backend/app/schemas.py`.
- Mira reads public listing data. The server validates search filters and
  limits requests before sending text to the provider. Avoid automatic
  retries because each model call can incur a charge.

### Offline maintenance

Stop all application writers before running the migration or reconciliation.
The `--offline` flag confirms this operational step. It does not stop traffic.
Use `python -m scripts.backfill_availability_guards --offline --reconcile`
to remove stale guards after investigating their source records.

Run `python -m scripts.cleanup_uploads` from `backend` to report unreferenced
managed uploads older than 24 hours. Review the report and check the target
database and Cloudinary account. With listing writes paused, add `--apply`
to delete those assets. Failed provider deletions can be retried.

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


### Catalogue rollout

The grid displays 24 cards and requests one extra to determine whether another
page exists. The public list endpoint still supports clients without a limit.
Search applies filters and sorting before returning a page.

To generate static listing previews, set `LISTING_PAGES_API` to the public API
origin during the frontend build. Refresh the build after catalogue changes.
Serve generated `/listings/<id>/index.html` files before the SPA fallback.
Without this option the browser still updates the title and canonical link.

From `backend`, run `python -m scripts.catalog_report` with a read-only database
connection to inspect installed indexes, time a first-page database query and
list unverified Cloudinary references. The report scans listing photos. Run it
off peak. Compare each item with provider upload history before recording any
ownership. Unverified assets remain excluded from remote deletion.
