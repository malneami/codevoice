from __future__ import annotations

from dataclasses import asdict
from typing import Dict, Iterable, List, Tuple

from .event_bus import Event, EventBus
from .models import (
    AuditEntry,
    CodeClosureOutcome,
    CodeSession,
    EscalationEvent,
    MedicationAdministration,
    MedicationCalculation,
    RoleAssignment,
    SessionStatus,
    TimelineEvent,
)


class CodeSessionEngine:
    def __init__(self, event_bus: EventBus) -> None:
        self.event_bus = event_bus
        self.counter = 0
        self.session: CodeSession | None = None

    def activate(self, code_type: str, age_group: str, location: str, now: int, actor: str) -> CodeSession:
        self.counter += 1
        code_id = f"CB-2026-{self.counter:04d}"
        self.session = CodeSession(
            code_id=code_id,
            code_type=code_type,
            age_group=age_group,
            location=location,
            start_time=now,
            status=SessionStatus.ACTIVE,
        )
        self._audit("session_activated", now, actor, "voice", {"location": location})
        self.event_bus.publish(
            Event(
                topic="session.activated",
                payload={"code_id": code_id, "code_type": code_type, "age_group": age_group, "location": location},
                occurred_at=now,
                idempotency_key=f"{code_id}:activate",
            )
        )
        return self.session

    def set_status(self, to_status: SessionStatus, now: int, actor: str, reason: str) -> None:
        if not self.session:
            raise ValueError("No active session")
        prev = self.session.status
        self.session.status = to_status
        self._audit("session_status_change", now, actor, "system", {"from": prev.value, "to": to_status.value, "reason": reason})
        self.event_bus.publish(
            Event(
                topic="session.status_changed",
                payload={"code_id": self.session.code_id, "from_status": prev.value, "to_status": to_status.value, "reason": reason},
                occurred_at=now,
                idempotency_key=f"{self.session.code_id}:status:{to_status.value}:{now}",
            )
        )

    def close(self, outcome: CodeClosureOutcome, now: int, actor: str) -> None:
        if not self.session:
            raise ValueError("No active session")
        self.session.closure = outcome
        self.set_status(SessionStatus.CLOSED, now, actor, "code closed")
        self.event_bus.publish(
            Event(
                topic="session.closed",
                payload={"code_id": self.session.code_id, **asdict(outcome)},
                occurred_at=now,
                idempotency_key=f"{self.session.code_id}:closed",
            )
        )

    def add_timeline(self, event_type: str, now: int, actor: str, source: str, payload: dict) -> None:
        if not self.session:
            raise ValueError("No active session")
        entry = TimelineEvent(
            event_id=f"{self.session.code_id}-{len(self.session.timeline)+1}",
            event_type=event_type,
            occurred_at=now,
            actor=actor,
            source=source,
            payload=payload,
        )
        self.session.timeline.append(entry)

    def _audit(self, action: str, now: int, actor: str, source: str, details: dict) -> None:
        if not self.session:
            return
        self.session.audit_log.append(
            AuditEntry(
                audit_id=f"{self.session.code_id}-AUD-{len(self.session.audit_log)+1}",
                occurred_at=now,
                actor=actor,
                source=source,
                action=action,
                session_id=self.session.code_id,
                details=details,
            )
        )


class RoleGovernanceEngine:
    def __init__(self, event_bus: EventBus, session_engine: CodeSessionEngine) -> None:
        self.event_bus = event_bus
        self.session_engine = session_engine
        self.thresholds = (60, 120, 180)

    def assign_team(self, roles: Iterable[Tuple[str, str, str]], now: int) -> None:
        session = self._session()
        for role_name, primary, backup in roles:
            role = RoleAssignment(role_name=role_name, primary_assignee=primary, backup_assignee=backup)
            session.team.append(role)
            self.event_bus.publish(
                Event(
                    topic="role.assigned",
                    payload={"code_id": session.code_id, "role_name": role_name, "primary_assignee": primary, "backup_assignee": backup},
                    occurred_at=now,
                    idempotency_key=f"{session.code_id}:role:{role_name}:assigned",
                )
            )

    def confirm(self, role_name: str, actor: str, now: int, source: str = "mobile") -> None:
        session = self._session()
        role = self._role(role_name)
        role.confirmed = True
        role.confirmed_at = now
        role.delay_seconds = max(0, now - session.start_time)
        self.session_engine.add_timeline("role_confirmed", now, actor, source, {"role_name": role_name})
        self.event_bus.publish(
            Event(
                topic="role.confirmed",
                payload={"code_id": session.code_id, "role_name": role_name, "actor": actor, "confirmation_time_sec": role.delay_seconds},
                occurred_at=now,
                idempotency_key=f"{session.code_id}:role:{role_name}:confirmed",
            )
        )

    def enforce(self, now: int) -> None:
        session = self._session()
        elapsed = now - session.start_time
        for role in session.team:
            if role.confirmed:
                continue
            if elapsed >= self.thresholds[0]:
                self.event_bus.publish(
                    Event(
                        topic="role.recall_required",
                        payload={"code_id": session.code_id, "role_name": role.role_name, "checkpoint_sec": self.thresholds[0]},
                        occurred_at=now,
                        idempotency_key=f"{session.code_id}:{role.role_name}:recall:{self.thresholds[0]}",
                    )
                )
            if elapsed >= self.thresholds[1]:
                self.event_bus.publish(
                    Event(
                        topic="role.backup_assigned",
                        payload={"code_id": session.code_id, "role_name": role.role_name, "backup_assignee": role.backup_assignee, "checkpoint_sec": self.thresholds[1]},
                        occurred_at=now,
                        idempotency_key=f"{session.code_id}:{role.role_name}:backup:{self.thresholds[1]}",
                    )
                )
            if elapsed >= self.thresholds[2]:
                escalation = EscalationEvent(level=4, reason=f"{role.role_name} missing", target="command_center", occurred_at=now)
                session.escalations.append(escalation)
                self.event_bus.publish(
                    Event(
                        topic="role.escalated",
                        payload={"code_id": session.code_id, "role_name": role.role_name, "level": escalation.level, "target": escalation.target, "reason": escalation.reason},
                        occurred_at=now,
                        idempotency_key=f"{session.code_id}:{role.role_name}:escalated:{self.thresholds[2]}",
                    )
                )

    def _session(self) -> CodeSession:
        if not self.session_engine.session:
            raise ValueError("No active session")
        return self.session_engine.session

    def _role(self, role_name: str) -> RoleAssignment:
        for role in self._session().team:
            if role.role_name == role_name:
                return role
        raise ValueError(f"Unknown role {role_name}")


class CPRTimerEngine:
    def __init__(self, event_bus: EventBus, session_engine: CodeSessionEngine, cycle_seconds: int = 120) -> None:
        self.event_bus = event_bus
        self.session_engine = session_engine
        self.cycle_seconds = cycle_seconds

    def tick(self, now: int) -> None:
        session = self._session()
        elapsed = now - session.start_time
        if elapsed <= 0 or elapsed % self.cycle_seconds != 0:
            return
        cycle_index = elapsed // self.cycle_seconds
        self.event_bus.publish(
            Event(
                topic="cpr.checkpoint_due",
                payload={
                    "code_id": session.code_id,
                    "cycle_index": cycle_index,
                    "checkpoint_sec": elapsed,
                    "prompt": "Check pulse and rhythm",
                },
                occurred_at=now,
                idempotency_key=f"{session.code_id}:cpr:{elapsed}",
            )
        )
        self.session_engine.add_timeline("cpr_checkpoint", now, "system", "system", {"cycle": cycle_index})

    def _session(self) -> CodeSession:
        if not self.session_engine.session:
            raise ValueError("No active session")
        return self.session_engine.session


class MedicationDoseEngine:
    def __init__(self, event_bus: EventBus, session_engine: CodeSessionEngine) -> None:
        self.event_bus = event_bus
        self.session_engine = session_engine
        self.protocol = {
            "adrenaline": {"mg_per_kg": 0.01, "max_mg": 1.0, "concentration_mg_per_ml": 1.0, "route": "IV"},
        }
        self.pending: Dict[str, MedicationCalculation] = {}

    def calculate(self, drug: str, weight_kg: float, now: int) -> MedicationCalculation:
        session = self._session()
        p = self.protocol[drug]
        dose = min(weight_kg * p["mg_per_kg"], p["max_mg"])
        volume = dose / p["concentration_mg_per_ml"]
        calc = MedicationCalculation(
            drug=drug,
            weight_kg=weight_kg,
            dose_mg=round(dose, 4),
            max_dose_mg=p["max_mg"],
            concentration_mg_per_ml=p["concentration_mg_per_ml"],
            volume_ml=round(volume, 4),
            route=p["route"],
        )
        self.pending[drug] = calc
        self.event_bus.publish(
            Event(
                topic="medication.calculated",
                payload={"code_id": session.code_id, "drug": drug, "dose_mg": calc.dose_mg, "volume_ml": calc.volume_ml, "route": calc.route, "max_dose_mg": calc.max_dose_mg},
                occurred_at=now,
                idempotency_key=f"{session.code_id}:med:{drug}:calc:{now}",
            )
        )
        return calc

    def confirm_and_log(self, drug: str, actor: str, now: int) -> MedicationAdministration:
        session = self._session()
        calc = self.pending[drug]
        calc.confirmed = True
        self.event_bus.publish(
            Event(
                topic="medication.confirmed",
                payload={"code_id": session.code_id, "drug": drug, "confirmed_by": actor},
                occurred_at=now,
                idempotency_key=f"{session.code_id}:med:{drug}:confirmed",
            )
        )
        admin = MedicationAdministration(
            drug=drug,
            dose_mg=calc.dose_mg,
            volume_ml=calc.volume_ml,
            route=calc.route,
            administered_at=now,
            actor=actor,
        )
        session.medications.append(admin)
        self.session_engine.add_timeline("medication_given", now, actor, "voice", {"drug": drug, "dose_mg": calc.dose_mg})
        self.event_bus.publish(
            Event(
                topic="medication.given",
                payload={"code_id": session.code_id, "drug": drug, "dose_mg": calc.dose_mg, "volume_ml": calc.volume_ml, "route": calc.route, "actor": actor},
                occurred_at=now,
                idempotency_key=f"{session.code_id}:med:{drug}:given:{now}",
            )
        )
        return admin

    def _session(self) -> CodeSession:
        if not self.session_engine.session:
            raise ValueError("No active session")
        return self.session_engine.session


class SmartRecorderEngine:
    def __init__(self, event_bus: EventBus, session_engine: CodeSessionEngine) -> None:
        self.event_bus = event_bus
        self.session_engine = session_engine
        self.rules = {
            "adrenaline": ("medication", "adrenaline"),
            "shock": ("defibrillation", "shock"),
            "intubated": ("airway", "intubation"),
            "rhythm": ("rhythm_check", "rhythm"),
        }

    def ingest_phrase(self, phrase: str, now: int, actor: str) -> None:
        lowered = phrase.lower()
        for token, mapping in self.rules.items():
            if token in lowered:
                event_type, normalized = mapping
                self.session_engine.add_timeline(event_type, now, actor, "voice", {"phrase": phrase, "normalized_value": normalized})
                self.event_bus.publish(
                    Event(
                        topic="recorder.event_detected",
                        payload={"code_id": self._session().code_id, "phrase": phrase, "event_type": event_type, "normalized_value": normalized},
                        occurred_at=now,
                        idempotency_key=f"{self._session().code_id}:rec:{event_type}:{now}",
                    )
                )
                return

    def _session(self) -> CodeSession:
        if not self.session_engine.session:
            raise ValueError("No active session")
        return self.session_engine.session


class ClinicalTriggerEngine:
    def __init__(self, event_bus: EventBus, session_engine: CodeSessionEngine) -> None:
        self.event_bus = event_bus
        self.session_engine = session_engine

    def detect(self, phrase: str, now: int) -> str | None:
        p = phrase.lower()
        suggestion = None
        trigger_name = None
        if "head trauma" in p and "low gcs" in p:
            trigger_name = "neuro_trauma"
            suggestion = "Suggest neurosurgery activation"
        elif "stemi" in p:
            trigger_name = "stemi_pathway"
            suggestion = "Suggest cardiology activation"
        if suggestion and trigger_name:
            self.event_bus.publish(
                Event(
                    topic="trigger.suggestion",
                    payload={"code_id": self._session().code_id, "trigger_name": trigger_name, "suggestion": suggestion, "requires_confirmation": True},
                    occurred_at=now,
                    idempotency_key=f"{self._session().code_id}:trigger:{trigger_name}:{now}",
                )
            )
        return suggestion

    def _session(self) -> CodeSession:
        if not self.session_engine.session:
            raise ValueError("No active session")
        return self.session_engine.session


class ReportEngine:
    def __init__(self, event_bus: EventBus, session_engine: CodeSessionEngine) -> None:
        self.event_bus = event_bus
        self.session_engine = session_engine

    def generate(self, now: int) -> Dict[str, object]:
        session = self._session()
        confirmed_roles = [r for r in session.team if r.confirmed]
        kpi = {
            "response_sla_pct": round((len(confirmed_roles) / len(session.team)) * 100, 1) if session.team else 0.0,
            "time_to_first_medication_sec": min((m.administered_at - session.start_time for m in session.medications), default=None),
            "escalation_rate": len(session.escalations),
            "documentation_completeness_pct": 100.0 if session.closure else 70.0,
        }
        report = {
            "code_id": session.code_id,
            "status": session.status.value,
            "timeline": [asdict(t) for t in session.timeline],
            "medications": [asdict(m) for m in session.medications],
            "escalations": [asdict(e) for e in session.escalations],
            "closure": asdict(session.closure) if session.closure else None,
            "kpi": kpi,
            "audit_entries": len(session.audit_log),
        }
        self.event_bus.publish(
            Event(
                topic="report.generated",
                payload={
                    "code_id": session.code_id,
                    "timeline_count": len(session.timeline),
                    "medication_count": len(session.medications),
                    "escalation_count": len(session.escalations),
                    "kpi": kpi,
                },
                occurred_at=now,
                idempotency_key=f"{session.code_id}:report:{now}",
            )
        )
        return report

    def _session(self) -> CodeSession:
        if not self.session_engine.session:
            raise ValueError("No active session")
        return self.session_engine.session
