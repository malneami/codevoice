from __future__ import annotations

from .engines import (
    CPRTimerEngine,
    ClinicalTriggerEngine,
    CodeSessionEngine,
    MedicationDoseEngine,
    ReportEngine,
    RoleGovernanceEngine,
    SmartRecorderEngine,
)
from .event_bus import EventBus
from .models import CodeClosureOutcome, SessionStatus


def run_pediatric_code_blue_simulation() -> dict:
    bus = EventBus()
    session_engine = CodeSessionEngine(bus)
    role_engine = RoleGovernanceEngine(bus, session_engine)
    cpr_engine = CPRTimerEngine(bus, session_engine)
    med_engine = MedicationDoseEngine(bus, session_engine)
    recorder = SmartRecorderEngine(bus, session_engine)
    trigger = ClinicalTriggerEngine(bus, session_engine)
    reporter = ReportEngine(bus, session_engine)

    t0 = 0
    session = session_engine.activate("Code Blue", "Pediatric", "Resus Room 2", t0, actor="charge_nurse")
    role_engine.assign_team(
        [
            ("Code Leader", "ED Consultant", "ED Registrar"),
            ("Airway", "Anesthesia", "Backup Anesthesia"),
            ("Medication Nurse", "Nurse A", "Nurse E"),
            ("Recorder", "Nurse B", "Nurse F"),
            ("Compressor 1", "Nurse C", "Nurse G"),
            ("Compressor 2", "Nurse D", "Nurse H"),
        ],
        now=t0,
    )

    role_engine.confirm("Code Leader", "ED Consultant", now=15, source="voice")
    role_engine.confirm("Medication Nurse", "Nurse A", now=22, source="mobile")
    role_engine.confirm("Recorder", "Nurse B", now=28, source="mobile")
    role_engine.confirm("Compressor 1", "Nurse C", now=35, source="mobile")
    role_engine.confirm("Compressor 2", "Nurse D", now=45, source="mobile")

    role_engine.enforce(now=60)
    role_engine.enforce(now=120)
    role_engine.confirm("Airway", "Anesthesia", now=125, source="voice")
    role_engine.enforce(now=180)

    cpr_engine.tick(now=120)
    cpr_engine.tick(now=240)

    calc = med_engine.calculate("adrenaline", weight_kg=15.0, now=80)
    med_engine.confirm_and_log("adrenaline", actor="Medication Nurse", now=90)

    recorder.ingest_phrase("Adrenaline given", now=90, actor="Nurse A")
    recorder.ingest_phrase("Shock 50 joules", now=130, actor="ED Consultant")
    recorder.ingest_phrase("Intubated", now=150, actor="Anesthesia")

    suggestion = trigger.detect("Low GCS with head trauma", now=160)
    assert suggestion is not None

    session_engine.set_status(SessionStatus.CLOSING, now=300, actor="Code Leader", reason="team requested closure")
    session_engine.close(
        CodeClosureOutcome(rosc=True, disposition="PICU transfer", delay_reason=None, notes="ROSC achieved"),
        now=310,
        actor="Code Leader",
    )
    report = reporter.generate(now=311)

    report["dose_check"] = {"expected_adrenaline_mg": 0.15, "calculated_mg": calc.dose_mg}
    report["event_count"] = len(bus.history)
    report["session_id"] = session.code_id
    return report
