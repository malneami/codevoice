from __future__ import annotations

from dataclasses import asdict, is_dataclass
from pathlib import Path
from time import time
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .auth import AuthContext, get_auth_context, require_permission
from .event_bus import Event, EventBus
from .models import CodeClosureOutcome
from .persistence import CodeSessionRepository
from .realtime import RealtimeConnectionManager
from .voice import VoiceIntentEngine, WakeWordEngine
from .workflow_service import WorkflowService, session_from_snapshot


def _now() -> int:
    return int(time())


def _to_dict(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, list):
        return [_to_dict(item) for item in value]
    if isinstance(value, dict):
        return {key: _to_dict(item) for key, item in value.items()}
    return value


class ActivateSessionRequest(BaseModel):
    code_type: str = Field(default="Code Blue")
    age_group: str = Field(default="Pediatric")
    location: str
    actor: str = Field(default="charge_nurse")
    roles: List[Dict[str, str]] = Field(default_factory=list)
    now: Optional[int] = None


class ConfirmRoleRequest(BaseModel):
    role_name: str
    actor: str
    source: str = Field(default="mobile")
    now: Optional[int] = None


class EnforceRolesRequest(BaseModel):
    now: Optional[int] = None


class MedicationCalculateRequest(BaseModel):
    drug: str
    weight_kg: float
    now: Optional[int] = None


class MedicationConfirmGivenRequest(BaseModel):
    drug: str
    actor: str
    now: Optional[int] = None


class VoiceIngestRequest(BaseModel):
    phrase: str
    actor: str
    now: Optional[int] = None


class CloseSessionRequest(BaseModel):
    actor: str
    rosc: bool
    disposition: str
    delay_reason: Optional[str] = None
    notes: str = ""
    now: Optional[int] = None


class OverrideActionRequest(BaseModel):
    reason: str
    now: Optional[int] = None


class VoiceNormalizeRequest(BaseModel):
    phrase: str


class WakeWordRequest(BaseModel):
    phrase: str
    now: Optional[int] = None


class WakeCommandRequest(BaseModel):
    phrase: str
    now: Optional[int] = None


class WakeConfirmRequest(BaseModel):
    confirm: bool = True
    now: Optional[int] = None


class VoiceInteractiveRequest(BaseModel):
    phrase: str
    now: Optional[int] = None


class CodeVoiceService:
    def __init__(self) -> None:
        bus = EventBus()
        self.event_bus = bus
        self.repository = CodeSessionRepository()
        self.workflow = WorkflowService(self.repository, bus)
        self.voice = VoiceIntentEngine()
        self.wake_word = WakeWordEngine()
        self.realtime = RealtimeConnectionManager()
        self.event_bus.subscribe("*", self.realtime.publish)

    def require_session_id(self, session_id: str) -> Dict[str, Any]:
        snapshot = self.repository.get_session_snapshot(session_id)
        if not snapshot:
            raise HTTPException(status_code=404, detail="Session not found")
        return snapshot


service = CodeVoiceService()
app = FastAPI(title="CodeVoice AI API", version="0.1.0")
UI_DIR = Path(__file__).resolve().parent.parent / "ui"
app.mount("/ui", StaticFiles(directory=UI_DIR, html=True), name="ui")


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/ui/command-center.html")


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/sessions/activate")
def activate_session(request: ActivateSessionRequest, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "activate")
    now = request.now or _now()
    session = service.workflow.activate(
        code_type=request.code_type,
        age_group=request.age_group,
        location=request.location,
        now=now,
        actor=auth.actor or request.actor,
        roles=request.roles or None,
    )
    return {"session": session}


@app.post("/sessions/{session_id}/roles/confirm")
def confirm_role(session_id: str, request: ConfirmRoleRequest, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, str]:
    require_permission(auth, "confirm_role")
    service.require_session_id(session_id)
    now = request.now or _now()
    try:
        service.workflow.confirm_role(session_id, request.role_name, request.actor or auth.actor, now=now, source=request.source)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "confirmed"}


@app.post("/sessions/{session_id}/roles/enforce")
def enforce_roles(session_id: str, request: EnforceRolesRequest, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, str]:
    require_permission(auth, "enforce")
    service.require_session_id(session_id)
    now = request.now or _now()
    service.workflow.enforce_roles(session_id, now=now)
    return {"status": "enforced"}


@app.post("/sessions/{session_id}/medications/calculate")
def calculate_medication(session_id: str, request: MedicationCalculateRequest, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "med_calculate")
    service.require_session_id(session_id)
    now = request.now or _now()
    try:
        result = service.workflow.calculate_medication(session_id, request.drug, request.weight_kg, now=now)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=f"Unsupported drug {request.drug}") from exc
    return {"calculation": result, "requires_confirmation": True}


@app.post("/sessions/{session_id}/medications/confirm-given")
def confirm_medication_given(session_id: str, request: MedicationConfirmGivenRequest, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "med_confirm")
    service.require_session_id(session_id)
    now = request.now or _now()
    try:
        administration = service.workflow.confirm_medication(session_id, request.drug, request.actor or auth.actor, now=now)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=f"No pending calculation for {request.drug}") from exc
    return {"administration": administration, "confirmed_by": request.actor or auth.actor}


@app.post("/sessions/{session_id}/voice/ingest")
def ingest_voice(session_id: str, request: VoiceIngestRequest, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "voice_ingest")
    service.require_session_id(session_id)
    now = request.now or _now()
    suggestion = service.workflow.ingest_voice(session_id, request.phrase, request.actor or auth.actor, now=now)
    return {"status": "ingested", "suggestion": suggestion}


@app.post("/sessions/{session_id}/close")
def close_session(session_id: str, request: CloseSessionRequest, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, str]:
    require_permission(auth, "close")
    service.require_session_id(session_id)
    now = request.now or _now()
    outcome = CodeClosureOutcome(
        rosc=request.rosc,
        disposition=request.disposition,
        delay_reason=request.delay_reason,
        notes=request.notes,
    )
    service.workflow.close(session_id, actor=request.actor or auth.actor, now=now, outcome=outcome)
    return {"status": "closed"}


@app.get("/sessions/{session_id}/report")
def get_report(session_id: str, now: Optional[int] = None, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "report_read")
    service.require_session_id(session_id)
    current = now or _now()
    report = service.workflow.report(session_id, now=current)
    return {"report": report}


@app.get("/sessions/{session_id}/snapshot")
def get_session_snapshot(session_id: str, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "report_read")
    payload = service.repository.get_session_snapshot(session_id)
    if not payload:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return {"session": payload}


@app.get("/dashboards/command-center")
def command_center_overview(auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "report_read")
    active = service.repository.list_active_sessions()
    return {
        "active_codes": len(active),
        "active_sessions": active,
    }


@app.get("/dashboards/quality")
def quality_dashboard(auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "report_read")
    sessions = service.repository.list_sessions()
    if not sessions:
        return {"kpi": {"total_sessions": 0, "response_sla_avg": 0.0, "time_to_first_med_avg": None, "documentation_completeness_avg": 0.0}}
    reports = [service.workflow.report(session["code_id"], now=_now()) for session in sessions if session.get("status") == "closed"]
    if not reports:
        return {"kpi": {"total_sessions": len(sessions), "response_sla_avg": 0.0, "time_to_first_med_avg": None, "documentation_completeness_avg": 0.0}}
    response = [r["kpi"]["response_sla_pct"] for r in reports]
    med = [r["kpi"]["time_to_first_medication_sec"] for r in reports if r["kpi"]["time_to_first_medication_sec"] is not None]
    docs = [r["kpi"]["documentation_completeness_pct"] for r in reports]
    return {
        "kpi": {
            "total_sessions": len(sessions),
            "response_sla_avg": round(sum(response) / len(response), 2),
            "time_to_first_med_avg": round(sum(med) / len(med), 2) if med else None,
            "documentation_completeness_avg": round(sum(docs) / len(docs), 2),
        }
    }


@app.post("/voice/normalize")
def normalize_voice(request: VoiceNormalizeRequest, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "voice_ingest")
    intent = service.voice.normalize(request.phrase)
    return {"intent": asdict(intent), "requires_confirmation": service.voice.requires_confirmation(intent)}


def _execute_confirmed_intent(intent: Dict[str, Any], actor: str, now: int) -> Dict[str, Any]:
    if intent["intent"] == "activate_code_blue":
        location = intent.get("entities", {}).get("location", "Resus Room 2")
        activated = service.workflow.activate(
            code_type="Code Blue",
            age_group="Pediatric",
            location=location,
            now=now,
            actor=actor,
            roles=None,
        )
        announcement_en = f"Code Blue Pediatric, Emergency Department, {location}"
        announcement_ar = f"كود بلو أطفال، قسم الطوارئ، {location}"
        service.event_bus.publish(
            Event(
                topic="announcement.code_activated",
                payload={
                    "code_id": activated["code_id"],
                    "code_type": "Code Blue",
                    "age_group": "Pediatric",
                    "location": location,
                    "message_en": announcement_en,
                    "message_ar": announcement_ar,
                },
                occurred_at=now,
                idempotency_key=f"announce:{activated['code_id']}:{now}",
            )
        )
        return {
            "status": "activated",
            "session_id": activated["code_id"],
            "announcement_en": announcement_en,
            "announcement_ar": announcement_ar,
        }
    return {"status": "accepted", "intent": intent}


@app.post("/voice/wake-word")
def wake_word(request: WakeWordRequest, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "voice_ingest")
    now = request.now or _now()
    session = service.wake_word.detect_wake_word(auth.actor, request.phrase, now)
    if not session:
        return {"state": "idle_wait_wake", "message": "Wake word not detected"}
    service.event_bus.publish(
        Event(
            topic="voice.wake_detected",
            payload={"actor": auth.actor, "state": session.state, "message": session.acknowledged_phrase},
            occurred_at=now,
            idempotency_key=f"wake:{auth.actor}:{now}",
        )
    )
    return {"state": session.state, "message": session.acknowledged_phrase, "window_expires_at": session.window_expires_at}


@app.post("/voice/wake-command")
def wake_command(request: WakeCommandRequest, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "voice_ingest")
    now = request.now or _now()
    try:
        intent = service.voice.normalize(request.phrase)
        session = service.wake_word.capture_command(auth.actor, intent, now)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    summary = request.phrase
    return {
        "state": session.state,
        "intent": asdict(intent),
        "requires_confirmation": True,
        "prompt": f"{summary}. Confirm?",
    }


@app.post("/voice/wake-confirm")
def wake_confirm(request: WakeConfirmRequest, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "voice_ingest")
    now = request.now or _now()
    if not request.confirm:
        service.wake_word.cancel(auth.actor)
        return {"status": "cancelled", "message": "Command cancelled. Say coder1 to try again."}
    try:
        intent = service.wake_word.consume_pending(auth.actor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return _execute_confirmed_intent(asdict(intent), actor=auth.actor, now=now)


@app.post("/voice/interactive")
def voice_interactive(request: VoiceInteractiveRequest, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "voice_ingest")
    now = request.now or _now()
    phrase = request.phrase.strip()
    lowered = phrase.lower()

    wake = service.wake_word.detect_wake_word(auth.actor, phrase, now)
    if wake:
        service.event_bus.publish(
            Event(
                topic="voice.wake_detected",
                payload={"actor": auth.actor, "state": wake.state, "message": wake.acknowledged_phrase},
                occurred_at=now,
                idempotency_key=f"wake:{auth.actor}:{now}",
            )
        )
        return {
            "state": wake.state,
            "message": wake.acknowledged_phrase,
            "next_prompt": "Say one command.",
        }

    session = service.wake_word.get_session(auth.actor, now)
    if not session:
        return {"state": "idle_wait_wake", "message": "Say coder1 to start."}

    if session.pending_command:
        if lowered in {"confirm", "yes", "confirmed", "تأكيد", "نعم"}:
            intent = service.wake_word.consume_pending(auth.actor)
            return _execute_confirmed_intent(asdict(intent), actor=auth.actor, now=now)
        if lowered in {"cancel", "no", "رفض", "لا"}:
            service.wake_word.cancel(auth.actor)
            return {"status": "cancelled", "message": "Command cancelled. Say coder1 to try again."}
        return {"state": "confirming_command", "message": "Please say confirm or cancel."}

    intent = service.voice.normalize(phrase)
    captured = service.wake_word.capture_command(auth.actor, intent, now)
    return {
        "state": captured.state,
        "intent": asdict(intent),
        "message": f"{phrase}. Confirm?",
    }


@app.post("/sessions/{session_id}/override")
def override_action(session_id: str, request: OverrideActionRequest, auth: AuthContext = Depends(get_auth_context)) -> Dict[str, Any]:
    require_permission(auth, "override")
    snapshot = service.require_session_id(session_id)
    snapshot.setdefault("audit_log", []).append(
        {
            "audit_id": f"{session_id}-OVR-{len(snapshot.get('audit_log', []))+1}",
            "occurred_at": request.now or _now(),
            "actor": auth.actor,
            "source": "manual",
            "action": "override",
            "session_id": session_id,
            "override_reason": request.reason,
            "details": {},
        }
    )
    service.repository.save_session(session_from_snapshot(snapshot))
    return {"status": "override_logged", "reason": request.reason}


@app.websocket("/ws/{channel}")
async def websocket_events(websocket: WebSocket, channel: str, session_id: Optional[str] = None) -> None:
    if channel not in {"command-center", "room-screen", "mobile", "all"}:
        await websocket.close(code=1008)
        return

    connection_id = await service.realtime.connect(websocket, channel=channel, session_id=session_id)
    try:
        await service.realtime.send_loop(connection_id)
    except WebSocketDisconnect:
        service.realtime.disconnect(connection_id)
