from __future__ import annotations

import os
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .models import CodeSession


class Base(DeclarativeBase):
    pass


class SessionSnapshot(Base):
    __tablename__ = "session_snapshots"

    code_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)


class CodeSessionRow(Base):
    __tablename__ = "code_sessions"

    code_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    code_type: Mapped[str] = mapped_column(String(64), nullable=False)
    age_group: Mapped[str] = mapped_column(String(64), nullable=False)
    location: Mapped[str] = mapped_column(String(128), nullable=False)
    start_time: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    closure_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RoleAssignmentRow(Base):
    __tablename__ = "role_assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    role_name: Mapped[str] = mapped_column(String(64), nullable=False)
    primary_assignee: Mapped[str] = mapped_column(String(128), nullable=False)
    backup_assignee: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    confirmed_at: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    arrived_at: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    delay_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class TimelineEventRow(Base):
    __tablename__ = "timeline_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)


class MedicationAdministrationRow(Base):
    __tablename__ = "medication_administrations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    drug: Mapped[str] = mapped_column(String(64), nullable=False)
    dose_mg: Mapped[float] = mapped_column(Float, nullable=False)
    volume_ml: Mapped[float] = mapped_column(Float, nullable=False)
    route: Mapped[str] = mapped_column(String(32), nullable=False)
    administered_at: Mapped[int] = mapped_column(Integer, nullable=False)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)


class EscalationEventRow(Base):
    __tablename__ = "escalation_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    target: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[int] = mapped_column(Integer, nullable=False)


class AuditEntryRow(Base):
    __tablename__ = "audit_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    audit_id: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[int] = mapped_column(Integer, nullable=False)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    override_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    details: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)


class RoleTemplateRow(Base):
    __tablename__ = "role_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    age_group: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    role_name: Mapped[str] = mapped_column(String(64), nullable=False)
    primary_default: Mapped[str] = mapped_column(String(128), nullable=False)
    backup_default: Mapped[str] = mapped_column(String(128), nullable=False)


class CodeSessionRepository:
    def __init__(self, database_url: Optional[str] = None) -> None:
        self.database_url = database_url or os.getenv("DATABASE_URL", "sqlite:///./codevoice.db")
        self.engine = create_engine(self.database_url, future=True)
        self.session_factory = sessionmaker(bind=self.engine, autoflush=False, autocommit=False, future=True)
        Base.metadata.create_all(self.engine)
        self.seed_role_templates()

    def save_session(self, session_obj: CodeSession) -> None:
        payload = asdict(session_obj)
        payload["status"] = session_obj.status.value
        now = datetime.now(timezone.utc)

        with self.session_factory() as db:
            current = db.get(SessionSnapshot, session_obj.code_id)
            if current:
                current.status = session_obj.status.value
                current.updated_at = now
                current.payload = payload
            else:
                current = SessionSnapshot(
                    code_id=session_obj.code_id,
                    status=session_obj.status.value,
                    updated_at=now,
                    payload=payload,
                )
                db.add(current)
            session_row = db.get(CodeSessionRow, session_obj.code_id)
            if session_row:
                session_row.status = session_obj.status.value
                session_row.closure_payload = payload.get("closure")
                session_row.updated_at = now
            else:
                session_row = CodeSessionRow(
                    code_id=session_obj.code_id,
                    code_type=session_obj.code_type,
                    age_group=session_obj.age_group,
                    location=session_obj.location,
                    start_time=session_obj.start_time,
                    status=session_obj.status.value,
                    closure_payload=payload.get("closure"),
                    updated_at=now,
                )
                db.add(session_row)

            db.query(RoleAssignmentRow).filter(RoleAssignmentRow.code_id == session_obj.code_id).delete()
            db.query(TimelineEventRow).filter(TimelineEventRow.code_id == session_obj.code_id).delete()
            db.query(MedicationAdministrationRow).filter(MedicationAdministrationRow.code_id == session_obj.code_id).delete()
            db.query(EscalationEventRow).filter(EscalationEventRow.code_id == session_obj.code_id).delete()
            db.query(AuditEntryRow).filter(AuditEntryRow.code_id == session_obj.code_id).delete()

            for role in payload.get("team", []):
                db.add(RoleAssignmentRow(code_id=session_obj.code_id, **role))
            for event in payload.get("timeline", []):
                db.add(
                    TimelineEventRow(
                        code_id=session_obj.code_id,
                        event_id=event["event_id"],
                        event_type=event["event_type"],
                        occurred_at=event["occurred_at"],
                        source=event["source"],
                        actor=event["actor"],
                        payload=event.get("payload", {}),
                    )
                )
            for med in payload.get("medications", []):
                db.add(MedicationAdministrationRow(code_id=session_obj.code_id, **med))
            for esc in payload.get("escalations", []):
                db.add(EscalationEventRow(code_id=session_obj.code_id, **esc))
            for audit in payload.get("audit_log", []):
                db.add(
                    AuditEntryRow(
                        code_id=session_obj.code_id,
                        audit_id=audit["audit_id"],
                        occurred_at=audit["occurred_at"],
                        actor=audit["actor"],
                        source=audit["source"],
                        action=audit["action"],
                        override_reason=audit.get("override_reason"),
                        details=audit.get("details", {}),
                    )
                )

            db.commit()

    def get_session_snapshot(self, code_id: str) -> Optional[Dict[str, Any]]:
        with self.session_factory() as db:
            row = db.get(SessionSnapshot, code_id)
            return row.payload if row else None

    def list_active_sessions(self) -> list[Dict[str, Any]]:
        with self.session_factory() as db:
            stmt = select(SessionSnapshot).where(SessionSnapshot.status.in_(["active", "closing"]))
            rows = db.execute(stmt).scalars().all()
            return [row.payload for row in rows]

    def list_sessions(self) -> list[Dict[str, Any]]:
        with self.session_factory() as db:
            rows = db.execute(select(SessionSnapshot)).scalars().all()
            return [row.payload for row in rows]

    def seed_role_templates(self) -> None:
        defaults = [
            ("Code Blue", "Pediatric", "Code Leader", "ED Consultant", "ED Registrar"),
            ("Code Blue", "Pediatric", "Airway", "Anesthesia", "Backup Anesthesia"),
            ("Code Blue", "Pediatric", "Medication Nurse", "Nurse A", "Nurse E"),
            ("Code Blue", "Pediatric", "Recorder", "Nurse B", "Nurse F"),
            ("Code Blue", "Pediatric", "Compressor 1", "Nurse C", "Nurse G"),
            ("Code Blue", "Pediatric", "Compressor 2", "Nurse D", "Nurse H"),
        ]
        with self.session_factory() as db:
            existing = db.execute(select(RoleTemplateRow)).scalars().all()
            if existing:
                return
            for code_type, age_group, role_name, primary_default, backup_default in defaults:
                db.add(
                    RoleTemplateRow(
                        code_type=code_type,
                        age_group=age_group,
                        role_name=role_name,
                        primary_default=primary_default,
                        backup_default=backup_default,
                    )
                )
            db.commit()

    def get_role_templates(self, code_type: str, age_group: str) -> List[Dict[str, str]]:
        with self.session_factory() as db:
            rows = db.execute(
                select(RoleTemplateRow).where(
                    RoleTemplateRow.code_type == code_type,
                    RoleTemplateRow.age_group == age_group,
                )
            ).scalars().all()
            return [
                {
                    "role_name": row.role_name,
                    "primary_assignee": row.primary_default,
                    "backup_assignee": row.backup_default,
                }
                for row in rows
            ]
