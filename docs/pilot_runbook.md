# CodeVoice Pilot Runbook

## Deploy
1. Configure environment variables: `DATABASE_URL`, `PILOT_API_TOKEN`.
2. Run `docker compose up --build`.
3. Validate `GET /health` with auth headers.

## Smoke Validation
1. Activate one code from command center.
2. Confirm one role from mobile.
3. Calculate and confirm adrenaline.
4. Close code and verify report.
5. Open quality dashboard and verify KPI update.

## Rollback
1. Stop API container.
2. Re-deploy previous tagged image.
3. Run smoke validation again.

## Incident Escalation
1. Clinical workflow outage: notify ED supervisor and command center.
2. Data persistence outage: switch to read-only mode, suspend activation.
3. Voice pipeline outage: continue manual entry workflow and log incident.
