from datetime import datetime, timezone

from cinema_agg.server.issue_summary import append_issue_summary, current_issue_summary


NOW = int(datetime(2026, 10, 6, 18, tzinfo=timezone.utc).timestamp() * 1000)


def incident(start=NOW+1000, failed=NOW-1000, **changes):
    return dict(cinema_id='wisla', title='Film', starts_at_ms=start,
                last_failure_ms=failed, last_outcome='network_error', **changes)


def data(incidents=None):
    return dict(generated_at='2026-10-06T18:00:00+00:00', seat_incidents=incidents or [],
                issues=['seat_incident_open', 'seat_errors_in_window', 'missed_jobs_in_window'],
                seats={'missed': 2})


def test_current_counts_exclude_recovery_cutoff_and_separate_history():
    report = data([incident(), incident(recovery={'outcome': 'success'}),
                   incident(expected_cutoff=True), incident(start=NOW-7200000, failed=NOW-7200000)])
    summary = '\n'.join(current_issue_summary(report))
    assert 'upcoming screenings: 1 | service issues: 0' in summary
    assert 'Historical unresolved' not in summary
    assert 'missed checks' not in summary
    assert '20:00:00 CEST' in summary


def test_recovery_does_not_claim_all_history_resolved():
    summary = '\n'.join(current_issue_summary(data([incident(start=NOW-7200000, failed=NOW-7200000)])))
    assert 'No current unresolved screening or service issues detected.' in summary
    assert 'Historical unresolved' not in summary


def test_telegram_unicode_budget_keeps_footer():
    message = append_issue_summary('😀'*5000, data([incident()]))
    assert len(message.encode('utf-16-le'))//2 <= 4096
    assert 'CURRENT OPEN ISSUES' in message


def test_service_problem_and_pending_verification_are_visible():
    report = data([incident(verification_pending=True)])
    report['issues'].append('worker_heartbeat_stale')
    summary = '\n'.join(current_issue_summary(report))
    assert 'upcoming screenings: 0 | service issues: 1' in summary
    assert 'Service: worker heartbeat stale' in summary
    assert 'awaiting schedule verification: 1' in summary


def test_recent_failure_for_passed_screening_is_not_current():
    report = data([incident(start=NOW-60000, failed=NOW-1000),
                   incident(start=NOW+3600000, failed=NOW-7200000)])
    summary = "\n".join(current_issue_summary(report))
    assert "Current unresolved upcoming screenings: 1" in summary
    assert "recent" not in summary.lower()
