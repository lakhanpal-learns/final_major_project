# Sentinel Frontend

Next.js App Router dashboard for the Sentinel synthetic banking intelligence platform.

## Requirements

- Node.js 20.9 or newer
- npm
- Sentinel FastAPI backend running on port 8000

## Setup

From the repository root:

```powershell
cd frontend
Copy-Item .env.example .env.local
npm install
npm run dev
```

Open http://localhost:3000.

The dashboard includes Data Lake, Fraud Monitoring and Fraud Investigation workspaces. It reads these backend endpoints:

- `GET /fraud/summary`
- `GET /fraud/predictions`
- `GET /fraud/predictions/{transaction_id}`
- `GET /fraud/investigations`
- `GET /fraud/investigations/{investigation_id}`
- `POST /fraud/investigations`
- `PATCH /fraud/investigations/{investigation_id}`
- `GET /data-lake/status`
- `GET /data-lake/quality`
- `GET /data-lake/recovery-policy`

The page refreshes automatically every 60 seconds and also provides a manual refresh action.

## API configuration

Set `NEXT_PUBLIC_API_BASE_URL` in `.env.local` if the backend is not at `http://localhost:8000`.

The backend permits the local frontend origin `http://localhost:3000` by default. Configure additional exact origins with the comma-separated `SENTINEL_CORS_ORIGINS` environment variable. Do not use wildcard origins for deployments that expose sensitive banking or investigation data.

## Current scope

The Data Lake workspace monitors operational storage and quality. The Fraud Monitoring workspace reads persisted model predictions, supports decision filtering and text search, paginates records, and loads canonical transaction/sender/receiver details. The Data Lake and Fraud Monitoring workspaces are read-only. Fraud Investigation supports opening cases, status changes, assignee labels, notes and append-only history. Assignee labels are not authenticated identities. Authentication, role-based authorization, shared AML case management and production deployment are not implemented.

Kafka broker connectivity and consumer lag are explicitly displayed as unmeasured when the backend reports `NOT_CHECKED` and `NOT_MEASURED`. The dashboard does not infer Kafka health from Parquet health.

Recovery is not executable from the dashboard. Operators must use the documented backend CLI after reviewing the recovery policy.
