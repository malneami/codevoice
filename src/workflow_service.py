from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, List, Optional

from .engines import (
    ClinicalTriggerEngine,
    CodeSessionEngine,
    MedicationDoseEngine,
    ReportEngine,
    RoleGovernanceEngine,
    SmartRecorderEngine,
)
from .event_bus import EventBus
from .models import (
    AuditEntry,
    CodeClosureOutcome,
    CodeSession,
    EscalationEvent,
    MedicationAdministration,
    RoleAssignment,
    SessionStatus,
    TimelineEvent,
)
from .persistence import CodeSessionRepository


def session_from_snapshot(snapshot: Dict[str, Any]) -> CodeSession:
    return CodeSession(
        code_id=snapshot["code_id"],
        code_type=snapshot["code_type"],
        age_group=snapshot["age_group"],
        location=snapshot["location"],
        start_time=snapshot["start_time"],
        status=SessionStatus(snapshot["status"]),
        team=[RoleAssignment(**role) for role in snapshot.get("team", [])],
        timeline=[TimelineEvent(**event) for event in snapshot.get("timeline", [])],
        medications=[MedicationAdministration(**med) for med in snapshot.get("medications", [])],
        procedures=snapshot.get("procedures", []),
        escalations=[EscalationEvent(**esc) for esc in snapshot.get("escalations", [])],
        audit_log=[AuditEntry(**audit) for audit in snapshot.get("audit_log", [])],
        closure=CodeClosureOutcome(**snapshot["closure"]) if snapshot.get("closure") else None,
    )


class WorkflowService:
    def __init__(self, repository: CodeSessionRepository, event_bus: EventBus) -> None:
        self.repository = repository
        self.event_bus = event_bus
        self.session_engine = CodeSessionEngine(event_bus)
        self.role_engine = RoleGovernanceEngine(event_bus, self.session_engine)
        self.med_engine = MedicationDoseEngine(event_bus, self.session_engine)
        self.recorder_engine = SmartRecorderEngine(event_bus, self.session_engine)
        self.trigger_engine = ClinicalTriggerEngine(event_bus, self.session_engine)
        self.report_engine = ReportEngine(event_bus, self.session_engine)
        self.pending_medications: Dict[str, Dict[str, Any]] = {}

    def _hydrate(self, session_id: str) -> CodeSession:
        snapshot = self.repository.get_session_snapshot(session_id)
        if not snapshot:
            raise ValueError("Session not found")
        session = session_from_snapshot(snapshot)
        self.session_engine.session = session
        return session

    def _persist(self) -> None:
        if self.session_engine.session:
            self.repository.save_session(self.session_engine.session)

    def activate(self, code_type: str, age_group: str, location: str, now: int, actor: str, roles: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
        session = self.session_engine.activate(code_type=code_type, age_group=age_group, location=location, now=now, actor=actor)
        role_payload = roles if roles else self.repository.get_role_templates(code_type, age_group)
        if role_payload:
            self.role_engine.assign_team(
                [(role["role_name"], role["primary_assignee"], role.get("backup_assignee", "")) for role in role_payload],
                now=now,
            )
        self._persist()
        return asdict(session)

    def confirm_role(self, session_id: str, role_name: str, actor: str, now: int, source: str) -> None:
        self._hydrate(session_id)
        self.role_engine.confirm(role_name, actor, now=now, source=source)
        self._persist()

    def enforce_roles(self, session_id: str, now: int) -> None:
        self._hydrate(session_id)
        self.role_engine.enforce(now=now)
        self._persist()

    def calculate_medication(self, session_id: str, drug: str, weight_kg: float, now: int) -> Dict[str, Any]:
        self._hydrate(session_id)
        calculation = self.med_engine.calculate(drug, weight_kg, now=now)
        self.pending_medications.setdefault(session_id, {})[drug] = asdict(calculation)
        self._persist()
        return asdict(calculation)

    def confirm_medication(self, session_id: str, drug: str, actor: str, now: int) -> Dict[str, Any]:
        self._hydrate(session_id)
        pending = self.pending_medications.get(session_id, {}).get(drug)
        if pending:
            # Reconstruct pending calculation for current engine instance.
            self.med_engine.calculate(drug=drug, weight_kg=pending["weight_kg"], now=now)
        administration = self.med_engine.confirm_and_log(drug, actor, now=now)
        self._persist()
        return asdict(administration)

    def ingest_voice(self, session_id: str, phrase: str, actor: str, now: int) -> Optional[str]:
        self._hydrate(session_id)
        self.recorder_engine.ingest_phrase(phrase, now=now, actor=actor)
        suggestion = self.trigger_engine.detect(phrase, now=now)
        self._persist()
        return suggestion

    def close(self, session_id: str, actor: str, now: int, outcome: CodeClosureOutcome) -> None:
        self._hydrate(session_id)
        self.session_engine.set_status(SessionStatus.CLOSING, now=now, actor=actor, reason="closure initiated")
        self.session_engine.close(outcome=outcome, now=now + 1, actor=actor)
        self._persist()

    def report(self, session_id: str, now: int) -> Dict[str, Any]:
        self._hydrate(session_id)
        report = self.report_engine.generate(now=now)
        self._persist()
        return report
