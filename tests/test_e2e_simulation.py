from src.simulator import run_pediatric_code_blue_simulation


def test_end_to_end_pediatric_code_blue() -> None:
    report = run_pediatric_code_blue_simulation()

    assert report["closure"]["rosc"] is True
    assert report["dose_check"]["calculated_mg"] == report["dose_check"]["expected_adrenaline_mg"]
    assert report["kpi"]["time_to_first_medication_sec"] == 90
    assert report["kpi"]["response_sla_pct"] == 100.0
    assert report["event_count"] > 0
    assert report["timeline"]
