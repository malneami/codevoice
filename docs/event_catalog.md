# CodeVoice AI Event Catalog

## Idempotency Rule
- Every command-originating event must include `idempotency_key`.
- The event bus drops duplicates by `idempotency_key`.
- System-generated reminder/escalation events derive deterministic keys from session + level + checkpoint.

## Session Events
- `session.activated`
  - Payload: `code_id`, `code_type`, `age_group`, `location`, `actor_role`
- `session.status_changed`
  - Payload: `code_id`, `from_status`, `to_status`, `reason`
- `session.closed`
  - Payload: `code_id`, `rosc`, `disposition`, `delay_reason`, `notes`

## Role Governance Events
- `role.assigned`
  - Payload: `code_id`, `role_name`, `primary_assignee`, `backup_assignee`
- `role.confirmed`
  - Payload: `code_id`, `role_name`, `actor`, `confirmation_time_sec`
- `role.recall_required`
  - Payload: `code_id`, `role_name`, `checkpoint_sec`
- `role.backup_assigned`
  - Payload: `code_id`, `role_name`, `backup_assignee`, `checkpoint_sec`
- `role.escalated`
  - Payload: `code_id`, `role_name`, `level`, `target`, `reason`

## Resuscitation Events
- `cpr.cycle_started`
  - Payload: `code_id`, `cycle_index`, `start_time_sec`
- `cpr.checkpoint_due`
  - Payload: `code_id`, `cycle_index`, `checkpoint_sec`, `prompt`

## Medication Events
- `medication.calculation_requested`
  - Payload: `code_id`, `drug`, `weight_kg`, `age_group`
- `medication.calculated`
  - Payload: `code_id`, `drug`, `dose_mg`, `volume_ml`, `route`, `max_dose_mg`
- `medication.confirmed`
  - Payload: `code_id`, `drug`, `confirmed_by`
- `medication.given`
  - Payload: `code_id`, `drug`, `dose_mg`, `volume_ml`, `route`, `actor`

## Recorder + Trigger Events
- `recorder.event_detected`
  - Payload: `code_id`, `phrase`, `event_type`, `normalized_value`
- `trigger.suggestion`
  - Payload: `code_id`, `trigger_name`, `suggestion`, `requires_confirmation`
- `trigger.confirmed`
  - Payload: `code_id`, `trigger_name`, `confirmed_by`

## Reporting Events
- `report.generated`
  - Payload: `code_id`, `timeline_count`, `medication_count`, `escalation_count`, `kpi`
