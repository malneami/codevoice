# CodeVoice AI MVP Scope (Phase 2)

## Clinical Scope
- Pediatric Code Blue only.
- AI is assistive and does not execute autonomous clinical actions.
- All medication and trigger suggestions require human confirmation.

## Operational Scope
- Voice-first activation of code sessions.
- Role assignment, role confirmation, and escalation enforcement at 60/120/180 seconds.
- Continuous timeline capture of key code events.
- CPR 2-minute cycle prompts and event logging.
- Code closure workflow and final report generation.

## Platform Scope
- Command center data feed for active sessions, missing roles, and escalations.
- Room screen feed for timer, assigned roles, and timeline events.
- Mobile responder flow for role confirmation and task completion.
- Quality dashboard data feed for KPI and compliance analytics.

## Governance Scope
- Role-based access control payload fields are captured on all user actions.
- Every action is auditable with actor, source, timestamp, and optional override reason.
- Event data model supports coded terminology extensions (ICD-10, SNOMED) for future integration.
