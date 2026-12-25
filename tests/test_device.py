from cortex_ml.device import parse_exit_reason

RECORD = """
        timestamp=2026-12-25 14:0{n}:00 pid={pid} realUid=1 user=0
          process=dev.cortex.app reason={reason} subreason=0 (UNKNOWN) status=0
"""


def test_cleanup_after_a_crash_does_not_hide_the_crash():
    info = (
        RECORD.format(n=3, pid=20, reason="9 (EXCESSIVE RESOURCE USAGE)")
        + RECORD.format(n=2, pid=20, reason="4 (APP CRASH(EXCEPTION))")
        + RECORD.format(n=1, pid=10, reason="10 (USER REQUESTED)")
    )
    assert parse_exit_reason(info) == "APP CRASH(EXCEPTION)"


def test_no_record_is_reported_as_unknown():
    assert parse_exit_reason("") == "unknown, possibly out of memory"
