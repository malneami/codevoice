from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional


@dataclass
class VoiceIntent:
    intent: str
    phrase: str
    confidence: float
    entities: Dict[str, str]
    language: str


class VoiceIntentEngine:
    def __init__(self) -> None:
        self.threshold = 0.7

    def normalize(self, phrase: str) -> VoiceIntent:
        lowered = phrase.lower().strip()
        language = "ar" if any("\u0600" <= ch <= "\u06ff" for ch in phrase) else "en"
        entities: Dict[str, str] = {}
        if " in " in lowered:
            marker_index = lowered.index(" in ")
            entities["location"] = phrase[marker_index + 4 :].strip()
        elif " في " in phrase:
            entities["location"] = phrase.split(" في ", 1)[1].strip()
        if "activate code blue" in lowered or "تفعيل كود بلو" in lowered:
            return VoiceIntent(intent="activate_code_blue", phrase=phrase, confidence=0.95, entities=entities, language=language)
        if "medication nurse confirmed" in lowered or "تأكيد ممرض الأدوية" in lowered:
            return VoiceIntent(intent="role_confirmed", phrase=phrase, confidence=0.9, entities={"role_name": "Medication Nurse"}, language=language)
        if "close code" in lowered or "إغلاق الكود" in lowered:
            return VoiceIntent(intent="close_code", phrase=phrase, confidence=0.88, entities=entities, language=language)
        return VoiceIntent(intent="timeline_note", phrase=phrase, confidence=0.75, entities=entities, language=language)

    def requires_confirmation(self, intent: VoiceIntent) -> bool:
        return intent.confidence < self.threshold


@dataclass
class WakeSession:
    actor: str
    state: str
    acknowledged_phrase: str
    window_expires_at: int
    pending_command: Optional[VoiceIntent] = None


class WakeWordEngine:
    def __init__(self, wake_word: str = "coder1", command_window_seconds: int = 12) -> None:
        self.wake_word = wake_word.lower()
        self.command_window_seconds = command_window_seconds
        self.sessions: Dict[str, WakeSession] = {}

    def detect_wake_word(self, actor: str, phrase: str, now: int) -> Optional[WakeSession]:
        if self.wake_word in phrase.lower().strip():
            session = WakeSession(
                actor=actor,
                state="listening_for_command",
                acknowledged_phrase="CodeVoice ready.",
                window_expires_at=now + self.command_window_seconds,
            )
            self.sessions[actor] = session
            return session
        return None

    def ensure_active_window(self, actor: str, now: int) -> WakeSession:
        session = self.sessions.get(actor)
        if not session:
            raise ValueError("Wake word required")
        if now > session.window_expires_at:
            self.sessions.pop(actor, None)
            raise ValueError("Command window expired. Say coder1 to try again.")
        return session

    def capture_command(self, actor: str, intent: VoiceIntent, now: int) -> WakeSession:
        session = self.ensure_active_window(actor, now)
        session.pending_command = intent
        session.state = "confirming_command"
        return session

    def consume_pending(self, actor: str) -> VoiceIntent:
        session = self.sessions.get(actor)
        if not session or not session.pending_command:
            raise ValueError("No pending command")
        intent = session.pending_command
        self.sessions.pop(actor, None)
        return intent

    def get_session(self, actor: str, now: int) -> Optional[WakeSession]:
        session = self.sessions.get(actor)
        if not session:
            return None
        if now > session.window_expires_at:
            self.sessions.pop(actor, None)
            return None
        return session

    def cancel(self, actor: str) -> None:
        self.sessions.pop(actor, None)
