from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class SessionStatus(str, Enum):
    SHIFT_READY = "shift_ready"
    ACTIVE = "active"
    CLOSING = "closing"
    CLOSED = "closed"


@dataclass
class RoleAssignment:
    role_name: str
    primary_assignee: str
    backup_assignee: Optional[str] = None
    confirmed: bool = False
    confirmed_at: Optional[int] = None
    arrived_at: Optional[int] = None
    delay_seconds: Optional[int] = None


@dataclass
class TimelineEvent:
    event_id: str
    event_type: str
    occurred_at: int
    source: str
    actor: str
    payload: Dict[str, Any] = field(default_factory=dict)
    idempotency_key: Optional[str] = None


@dataclass
class MedicationCalculation:
    drug: str
    weight_kg: float
    dose_mg: float
    max_dose_mg: float
    concentration_mg_per_ml: float
    volume_ml: float
    route: str
    requires_confirmation: bool = True
    confirmed: bool = False


@dataclass
class MedicationAdministration:
    drug: str
    dose_mg: float
    volume_ml: float
    route: str
    administered_at: int
    actor: str


@dataclass
class EscalationEvent:
    level: int
    reason: str
    target: str
    occurred_at: int


@dataclass
class CodeClosureOutcome:
    rosc: bool
    disposition: str
    delay_reason: Optional[str] = None
    notes: str = ""


@dataclass
class AuditEntry:
    audit_id: str
    occurred_at: int
    actor: str
    source: str
    action: str
    session_id: str
    override_reason: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CodeSession:
    code_id: str
    code_type: str
    age_group: str
    location: str
    start_time: int
    status: SessionStatus
    team: List[RoleAssignment] = field(default_factory=list)
    timeline: List[TimelineEvent] = field(default_factory=list)
    medications: List[MedicationAdministration] = field(default_factory=list)
    procedures: List[Dict[str, Any]] = field(default_factory=list)
    escalations: List[EscalationEvent] = field(default_factory=list)
    audit_log: List[AuditEntry] = field(default_factory=list)
    closure: Optional[CodeClosureOutcome] = None
