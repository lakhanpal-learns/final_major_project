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

<badge>LOCAL VERIFICATION COMPLETE</badge>

The user confirmed the following local checks:

- Frontend dependencies installed successfully with `npm install`.
- ESLint completed successfully with `npm run lint`.
- Next.js production build completed successfully with `npm run build`, including linting and TypeScript validation.
- Backend test suite completed successfully with `python -m pytest` (the user reported the test run passed; an exact test count was not provided in this verification exchange).
- The dashboard started locally and the user confirmed that it was working against the backend API.

The ESLint 9 configuration uses `FlatCompat` from `@eslint/eslintrc` to adapt the Next.js `next/core-web-vitals` legacy configuration to flat config.

The production build emitted a non-fatal Next.js workspace-root warning because it detected both a parent-level `C:\Users\I Love My INDIA\package-lock.json` and the frontend lockfile. The build still completed successfully. The parent lockfile was not deleted or modified.

## Scope limitations

This task implements only the data-lake monitoring frontend slice. It does not implement the complete SRS navigation/workspaces, authentication, authorization, production deployment or Kafka consumer-lag measurement. The UI explicitly avoids interpreting `NOT_CHECKED` or `NOT_MEASURED` as healthy.

Local verification demonstrates the development setup on the user's machine; it is not evidence of production deployment, production-scale performance or live Kafka health.
