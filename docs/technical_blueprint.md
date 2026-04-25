# CodeVoice AI Phase 2 Technical Blueprint

## Runtime Architecture
- Event-driven core using in-process `EventBus` abstraction, designed to be replaced by Redis/NATS/Kafka.
- `CodeSessionEngine` is the lifecycle authority and single session state source.
- `RoleGovernanceEngine` enforces role response SLAs at 60/120/180 thresholds.
- `CPRTimerEngine` emits 2-minute rhythm checkpoints.
- `MedicationDoseEngine` applies protocol calculation, max-dose cap, and explicit confirmation logging.
- `SmartRecorderEngine` maps voice phrases to structured timeline events.
- `ClinicalTriggerEngine` emits assistive specialty suggestions requiring confirmation.
- `ReportEngine` composes quality and compliance outputs.

## API Contract (MVP Service Boundary)
- `POST /sessions/activate`
- `POST /sessions/{id}/roles/confirm`
- `POST /sessions/{id}/roles/enforce`
- `POST /sessions/{id}/medications/calculate`
- `POST /sessions/{id}/medications/confirm-given`
- `POST /sessions/{id}/voice/ingest`
- `POST /sessions/{id}/close`
- `GET /sessions/{id}/report`
- `GET /dashboards/quality`
- `POST /voice/normalize`
- `POST /sessions/{id}/override`

## Dashboard Data Feeds
- Command center
  - Active code count, missing role count, current escalation levels.
- Room screen
  - Code timer, confirmed roles, recent timeline events, CPR checkpoint prompts.
- Mobile app
  - Pending role confirmations, escalation notifications, assigned completion tasks.
- Quality dashboard
  - Response SLA, time to first medication, escalation rate, documentation completeness.

## MVP UI Surfaces
- `/ui/command-center.html` provides code activation, active-session monitoring, missing-role counts, and escalation counts.
- `/ui/room-screen.html?session_id=CB-2026-0001` provides bedside timer, role board, timeline, and live event feed.
- `/ui/mobile.html` provides role confirmation, medication calculation/confirmation, voice event ingestion, and responder alerts.

## Real-Time Transport
- `GET /dashboards/command-center` returns persisted command center state.
- `WS /ws/command-center` streams session, role, and report events.
- `WS /ws/room-screen?session_id=CB-2026-0001` streams live bedside events for one code.
- `WS /ws/mobile?session_id=CB-2026-0001` streams role, medication, and trigger events for responders.
- `WS /ws/all` is available for development and operational replay tooling.

## Interoperability and Governance Extension Points
- Action payload can include external identifiers for HIS/LIS/PACS/RCC systems.
- Timeline payload supports future coded fields for ICD-10 and SNOMED.
- Audit fields (`actor`, `source`, `override_reason`) preserve governance traceability.

## Pilot Security and RBAC
- Every protected endpoint requires headers: `X-Auth-Token`, `X-Actor`, `X-Actor-Role`.
- Pilot token defaults to `pilot-token` and is configurable with `PILOT_API_TOKEN`.
- Supported roles: `ed_consultant`, `nurse`, `anesthesia`, `supervisor`, `admin`, `coordinator`.
