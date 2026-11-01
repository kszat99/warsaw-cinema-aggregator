from cinema_agg.server.refresh_health import listing_uncertainty_only
from cinema_agg.server.alerts import format_alert_message, format_resolved_message
from test_refresh_messages import evidence


def test_missing_listing_is_not_a_stopped_collector_but_technical_failures_still_are():
    now = 1000000000
    latest = {"status": "partial", "finished_at_ms": now - 60000, "planned_scopes": 2}
    scopes = [
        {"outcome": "accepted"},
        {"outcome": "empty_unconfirmed", "previous_count": 1},
    ]
    assert listing_uncertainty_only(latest, scopes, now)
    assert not listing_uncertainty_only(latest, scopes, now + 8 * 3600000)
    for failure in ["timeout", "http_error", "count_drop_quarantined"]:
        scopes[1]["outcome"] = failure
        assert not listing_uncertainty_only(latest, scopes, now)
    latest["planned_scopes"] = 3
    assert not listing_uncertainty_only(latest, scopes, now)


def test_alert_labels_uncertainty_and_keeps_affected_dates():
    data = evidence()
    data["refresh"]["listing_uncertainty_only"] = True
    data["refresh"]["scopes"][0].update(
        outcome="empty_unconfirmed",
        empty_responses_3days=6,
        first_empty_at_ms=1790791965798,
    )
    message = format_alert_message("latest_refresh_failed_or_partial", data)
    assert "schedule listings need verification" in message
    assert "Empty responses in last 3 days: 6" in message
    assert "previous schedule retained" in message
    recovery = format_resolved_message("schedule_refresh_stale", data)
    assert "reclassified" in recovery and "remain unresolved" in recovery


def test_completed_process_can_warn_without_rewriting_partial_audit(tmp_path):
    import sqlite3
    from cinema_agg.server.database import migrate
    from cinema_agg.server.refresh_health import completion_result

    path = tmp_path / "audit.sqlite3"
    migrate(path)
    with sqlite3.connect(path) as db:
        db.execute(
            "INSERT INTO fetch_runs(id,status,started_at_ms,finished_at_ms,planned_scopes) VALUES('x','partial',1,100,2)"
        )
        for cinema, outcome, prior in [
            ("a", "accepted", 0),
            ("b", "empty_unconfirmed", 1),
        ]:
            db.execute(
                "INSERT INTO fetch_results(run_id,cinema_id,target_date,outcome,count,previous_count,duration_ms,observed_at_ms) VALUES('x',?,'2026-11-01',?,0,?,1,100)",
                (cinema, outcome, prior),
            )
    result = completion_result(path, {"run_id": "x", "status": "partial"}, 101)
    assert result["status"] == "completed_with_listing_uncertainty"
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT status FROM fetch_runs").fetchone()[0] == "partial"
        db.execute("UPDATE fetch_results SET outcome='http_error' WHERE cinema_id='b'")
    assert (
        completion_result(path, {"run_id": "x", "status": "partial"}, 101)["status"]
        == "partial"
    )
