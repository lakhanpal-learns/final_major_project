# Task 22 — Data Lake Frontend Dashboard

## Objective

Establish the initial Next.js frontend in the repository and connect a read-only operational dashboard to the Task 21 FastAPI data-lake endpoints.

## Implementation

Created the `frontend/` Next.js App Router application with TypeScript and responsive CSS.

The first dashboard view displays:

- Overall local data-lake filesystem status.
- Bronze, Silver, Quarantine and Gold file, row and byte counts.
- Latest file modification timestamps.
- Per-topic/partition Bronze, Silver and Quarantine row counts and offset ranges.
- Data-quality reconciliation status and individual checks.
- Available Gold aggregate output files.
- Kafka broker connectivity and consumer lag using the backend's explicit reported values.
- Recovery policy and operator CLI command, without an API-triggered recovery action.

The dashboard refreshes on page load, every 60 seconds and through a manual refresh button. Each endpoint is requested independently so one failed request does not hide successful responses from the other endpoints.

## Backend browser access

Added FastAPI CORS middleware. The default allowed origin is exactly `http://localhost:3000`. Additional origins can be configured through comma-separated `SENTINEL_CORS_ORIGINS`. Credentials are disabled and only GET/OPTIONS methods are allowed.

Added tests for the allowed local origin and rejection of an unlisted origin.

## Run locally

Terminal 1 — backend:

```powershell
cd backend
uvicorn app.main:app --reload
```

Terminal 2 — frontend:

```powershell
cd frontend
Copy-Item .env.example .env.local
npm install
npm run dev
```

Open `http://localhost:3000`.

## Verification status

Source files and tests have been committed. Automated backend tests, frontend dependency installation, TypeScript checks, production build and browser runtime verification must be run locally before Task 22 is marked complete.

## Scope limitations

This task implements only the data-lake monitoring frontend slice. It does not implement the complete SRS navigation/workspaces, authentication, authorization, production deployment or Kafka consumer-lag measurement. The UI explicitly avoids interpreting `NOT_CHECKED` or `NOT_MEASURED` as healthy.
