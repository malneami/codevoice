from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, Set

from fastapi import Header, HTTPException


@dataclass
class AuthContext:
    actor: str
    role: str


ROLE_PERMISSIONS: Dict[str, Set[str]] = {
    "ed_consultant": {"activate", "close", "confirm_role", "enforce", "med_calculate", "med_confirm", "voice_ingest", "report_read"},
    "nurse": {"confirm_role", "med_calculate", "med_confirm", "voice_ingest", "report_read"},
    "anesthesia": {"confirm_role", "voice_ingest", "report_read"},
    "supervisor": {"report_read", "enforce", "override"},
    "admin": {"activate", "close", "confirm_role", "enforce", "med_calculate", "med_confirm", "voice_ingest", "report_read", "override"},
    "coordinator": {"activate", "report_read"},
}


def get_auth_context(
    x_auth_token: str = Header(default=""),
    x_actor: str = Header(default="system"),
    x_actor_role: str = Header(default="admin"),
) -> AuthContext:
    expected = os.getenv("PILOT_API_TOKEN", "pilot-token")
    if x_auth_token != expected:
        raise HTTPException(status_code=401, detail="Invalid authentication token")
    role = x_actor_role.lower()
    if role not in ROLE_PERMISSIONS:
        raise HTTPException(status_code=403, detail="Unknown role")
    return AuthContext(actor=x_actor, role=role)


def require_permission(context: AuthContext, permission: str) -> None:
    if permission not in ROLE_PERMISSIONS.get(context.role, set()):
        raise HTTPException(status_code=403, detail=f"Role {context.role} cannot perform {permission}")
