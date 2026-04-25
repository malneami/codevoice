from fastapi.testclient import TestClient

from src.api import app

HEADERS = {
    "X-Auth-Token": "pilot-token",
    "X-Actor": "test.user",
    "X-Actor-Role": "admin",
}


def test_api_session_flow() -> None:
    client = TestClient(app)

    activate_response = client.post(
        "/sessions/activate",
        json={
            "location": "Resus Room 2",
            "now": 0,
            "roles": [
                {
                    "role_name": "Medication Nurse",
                    "primary_assignee": "Nurse A",
                    "backup_assignee": "Nurse E",
                }
            ],
        },
        headers=HEADERS,
    )
    assert activate_response.status_code == 200
    session_id = activate_response.json()["session"]["code_id"]

    med_calc = client.post(
        f"/sessions/{session_id}/medications/calculate",
        json={"drug": "adrenaline", "weight_kg": 15, "now": 10},
        headers=HEADERS,
    )
    assert med_calc.status_code == 200
    assert med_calc.json()["calculation"]["dose_mg"] == 0.15

    med_given = client.post(
        f"/sessions/{session_id}/medications/confirm-given",
        json={"drug": "adrenaline", "actor": "Nurse A", "now": 20},
        headers=HEADERS,
    )
    assert med_given.status_code == 200

    close_response = client.post(
        f"/sessions/{session_id}/close",
        json={"actor": "Code Leader", "rosc": True, "disposition": "PICU transfer", "notes": "stable", "now": 200},
        headers=HEADERS,
    )
    assert close_response.status_code == 200

    report_response = client.get(f"/sessions/{session_id}/report", params={"now": 210}, headers=HEADERS)
    assert report_response.status_code == 200
    assert report_response.json()["report"]["closure"]["rosc"] is True

    snapshot_response = client.get(f"/sessions/{session_id}/snapshot", headers=HEADERS)
    assert snapshot_response.status_code == 200
    assert snapshot_response.json()["session"]["code_id"] == session_id

    command_center_response = client.get("/dashboards/command-center", headers=HEADERS)
    assert command_center_response.status_code == 200


def test_websocket_receives_realtime_events() -> None:
    client = TestClient(app)

    with client.websocket_connect("/ws/command-center") as websocket:
        ready = websocket.receive_json()
        assert ready["type"] == "connection.ready"
        assert ready["channel"] == "command-center"

        response = client.post(
            "/sessions/activate",
            json={
                "location": "Resus Room 3",
                "now": 0,
            },
            headers=HEADERS,
        )
        assert response.status_code == 200

        message = websocket.receive_json()
        assert message["type"] == "event"
        assert message["event"]["topic"] == "session.activated"
        assert message["event"]["payload"]["location"] == "Resus Room 3"


def test_ui_pages_are_served() -> None:
    client = TestClient(app)

    for path, marker in [
        ("/ui/command-center.html", "Command Center"),
        ("/ui/room-screen.html", "Room Screen"),
        ("/ui/mobile.html", "Mobile Responder"),
    ]:
        response = client.get(path)
        assert response.status_code == 200
        assert marker in response.text
        assert "createConversationModal" in response.text


def test_multi_session_and_quality_dashboard() -> None:
    client = TestClient(app)
    first = client.post("/sessions/activate", json={"location": "Resus Room 4", "now": 1}, headers=HEADERS).json()["session"]["code_id"]
    second = client.post("/sessions/activate", json={"location": "Resus Room 5", "now": 2}, headers=HEADERS).json()["session"]["code_id"]

    assert first != second
    assert client.post(f"/sessions/{first}/close", json={"actor": "Lead", "rosc": True, "disposition": "PICU", "now": 20}, headers=HEADERS).status_code == 200
    quality = client.get("/dashboards/quality", headers=HEADERS)
    assert quality.status_code == 200
    assert quality.json()["kpi"]["total_sessions"] >= 2


def test_voice_normalize_endpoint() -> None:
    client = TestClient(app)
    response = client.post("/voice/normalize", json={"phrase": "Activate Code Blue"}, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["intent"]["intent"] == "activate_code_blue"


def test_wake_word_activation_flow_with_announcement() -> None:
    client = TestClient(app)
    wake = client.post("/voice/wake-word", json={"phrase": "coder1", "now": 300}, headers=HEADERS)
    assert wake.status_code == 200
    assert wake.json()["state"] == "listening_for_command"

    command = client.post(
        "/voice/wake-command",
        json={"phrase": "Activate Code Blue in Resus Room 7", "now": 302},
        headers=HEADERS,
    )
    assert command.status_code == 200
    assert command.json()["intent"]["intent"] == "activate_code_blue"

    confirm = client.post("/voice/wake-confirm", json={"confirm": True, "now": 304}, headers=HEADERS)
    assert confirm.status_code == 200
    assert confirm.json()["status"] == "activated"
    assert "Resus Room 7" in confirm.json()["announcement_en"]


def test_voice_interactive_wake_single_command_flow() -> None:
    client = TestClient(app)
    first = client.post("/voice/interactive", json={"phrase": "coder1", "now": 500}, headers=HEADERS)
    assert first.status_code == 200
    assert first.json()["state"] == "listening_for_command"

    second = client.post("/voice/interactive", json={"phrase": "Activate Code Blue in Resus Room 9", "now": 502}, headers=HEADERS)
    assert second.status_code == 200
    assert second.json()["state"] == "confirming_command"

    third = client.post("/voice/interactive", json={"phrase": "confirm", "now": 504}, headers=HEADERS)
    assert third.status_code == 200
    assert third.json()["status"] == "activated"
    assert "Resus Room 9" in third.json()["announcement_en"]
