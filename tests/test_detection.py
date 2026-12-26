from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from rusnipez.core.detection import ChangeGuard, Changes, diff_open_sets, fingerprint
from rusnipez.settings import Settings

T0 = datetime(2026, 11, 16, 14, 0, tzinfo=UTC)
GOOD, STALE, OTHER = "good-snapshot", "stale-snapshot", "other-snapshot"


def test_diff_reports_only_changes_and_leaves_inputs_untouched() -> None:
    previous, current = {"10001", "10002"}, {"10002", "10003"}
    changes = diff_open_sets(previous, current)
    assert changes.opened == ["10003"]
    assert changes.closed == ["10001"]
    assert previous == {"10001", "10002"} and current == {"10002", "10003"}


def test_diff_of_identical_sets_is_empty() -> None:
    changes = diff_open_sets({"10001"}, {"10001"})
    assert changes.opened == [] and changes.closed == []


def test_diff_output_is_sorted() -> None:
    assert diff_open_sets(set(), {"30000", "10000", "20000"}).opened == ["10000", "20000", "30000"]


def guard() -> ChangeGuard:
    return ChangeGuard(ratio=0.02, minimum=50, confirm_after=timedelta(seconds=120))


def changes(opened: int = 0, closed: int = 0) -> Changes:
    return Changes(
        opened=[f"1{n:04d}" for n in range(opened)], closed=[f"2{n:04d}" for n in range(closed)]
    )


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def test_ordinary_polls_apply_immediately() -> None:
    g = guard()
    assert g.should_apply(15000, changes(opened=20, closed=30), at(0), GOOD)
    assert g.should_apply(15000, changes(opened=299), at(30), GOOD)  # just under 2% of 15000


def test_threshold_has_a_floor_for_small_terms() -> None:
    assert guard().should_apply(200, changes(closed=49), at(0), GOOD)
    assert not guard().should_apply(200, changes(closed=50), at(0), STALE)


def test_baseline_is_never_held() -> None:
    assert guard().should_apply(0, changes(opened=15000), at(0), GOOD)


def test_observed_stale_snapshot_is_never_applied() -> None:
    """Replays 21 Oct 2026: 4,308 sections vanished and 19 old ones reappeared
    for two polls, then everything returned."""
    g = guard()
    assert g.should_apply(15351, changes(), at(0), GOOD)
    assert not g.should_apply(15351, changes(opened=19, closed=4308), at(30), STALE)
    assert not g.should_apply(15351, changes(opened=19, closed=4308), at(60), STALE)
    assert g.should_apply(15351, changes(), at(90), GOOD)
    assert g.held_since is None


def test_reverted_snapshot_is_never_applied_again() -> None:
    """The same frozen snapshot returned 15 minutes later in the live run."""
    g = guard()
    assert not g.should_apply(15351, changes(closed=4308), at(0), STALE)
    assert g.should_apply(15351, changes(), at(60), GOOD)
    assert g.is_known_stale(STALE)
    for seconds in range(900, 1500, 30):  # served for ten minutes this time
        assert not g.should_apply(15351, changes(closed=4308), at(seconds), STALE)
    # A different mass change is still confirmed normally.
    assert not g.should_apply(15351, changes(opened=900), at(1500), OTHER)
    assert g.should_apply(15351, changes(opened=900), at(1620), OTHER)


def test_persistent_mass_change_applies_after_confirmation_window() -> None:
    g = guard()
    assert not g.should_apply(1000, changes(closed=1000), at(0), OTHER)
    assert not g.should_apply(1000, changes(closed=1000), at(90), OTHER)
    assert g.should_apply(1000, changes(closed=1000), at(120), OTHER)
    assert not g.is_known_stale(OTHER)  # confirmed changes are not remembered as stale
    # Confirmation is not sticky: the next mass change waits again.
    assert not g.should_apply(1000, changes(opened=500), at(150), GOOD)


def test_remembered_snapshots_are_bounded() -> None:
    g = guard()
    for n in range(ChangeGuard.MAX_REMEMBERED + 5):
        g.should_apply(1000, changes(closed=500), at(n * 60), f"stale-{n}")
        g.should_apply(1000, changes(), at(n * 60 + 30), GOOD)
    assert not g.is_known_stale("stale-0")
    assert g.is_known_stale(f"stale-{ChangeGuard.MAX_REMEMBERED + 4}")


def test_fingerprint_ignores_order() -> None:
    assert fingerprint({"10002", "10001"}) == fingerprint({"10001", "10002"})
    assert fingerprint({"10001"}) != fingerprint({"10002"})


@pytest.mark.parametrize("ratio", [0, 1, -0.5, 1.5])
def test_guard_rejects_invalid_ratio(ratio: float) -> None:
    with pytest.raises(ValueError):
        ChangeGuard(ratio=ratio, minimum=50, confirm_after=timedelta(seconds=120))


def default_guard() -> ChangeGuard:
    """A guard with the shipped defaults, ignoring any environment overrides."""
    fields = Settings.model_fields
    return ChangeGuard(
        ratio=fields["change_guard_ratio"].default,
        minimum=fields["change_guard_minimum"].default,
        confirm_after=timedelta(seconds=fields["change_guard_confirm_seconds"].default),
    )


def test_default_window_outlasts_the_stale_snapshot_of_5_dec_2026() -> None:
    """Replays 5 Dec 2026 from 7:47:18 PM ET: a stale list missing 3,650 of 11,957
    open sections was served for about three minutes. The old 120 s window applied
    it at the fifth poll, faking 3,650 closings and then 3,650 openings."""
    g = default_guard()
    for second in range(0, 181, 30):
        assert not g.should_apply(11957, changes(closed=3650), at(second), STALE)
    assert g.should_apply(11957, changes(opened=1), at(210), GOOD)  # upstream recovered
    assert g.is_known_stale(STALE)


def test_default_window_still_applies_a_lasting_mass_change() -> None:
    g = default_guard()
    window = g.confirm_after.total_seconds()
    assert not g.should_apply(11957, changes(closed=3650), at(0), OTHER)
    assert not g.should_apply(11957, changes(closed=3650), at(window - 30), OTHER)
    assert g.should_apply(11957, changes(closed=3650), at(window), OTHER)


def test_default_minimum_holds_the_stale_lists_of_a_small_term() -> None:
    """Replays Winter 2027 from 16 Dec 2026, 6:04 AM ET (#187): 144 sections were
    open and a stale list missed 46 of them for a minute, many times a day. The
    old minimum of 50 applied it, faking 46 closings and then 46 openings."""
    g = default_guard()
    for minutes in (0, 45, 60):
        assert not g.should_apply(144, changes(closed=46), at(minutes * 60), STALE)
        assert not g.should_apply(144, changes(closed=46), at(minutes * 60 + 30), STALE)
        assert g.should_apply(144, changes(), at(minutes * 60 + 60), GOOD)


def test_default_minimum_never_delays_ordinary_checks() -> None:
    # The largest real changes seen in one check: 7 in Winter, 22 in Spring.
    assert default_guard().should_apply(144, changes(opened=4, closed=3), at(0), GOOD)
    assert default_guard().should_apply(11957, changes(opened=22), at(0), GOOD)


def test_a_real_change_marked_stale_by_a_lagging_server_is_applied_in_the_end() -> None:
    """#189: a small term gains 12 sections, one server that is behind answers
    with the old list during the hold, and the new list then never changes."""
    g = default_guard()
    assert not g.should_apply(144, changes(opened=12), at(0), OTHER)
    assert g.should_apply(144, changes(), at(30), GOOD)  # the lagging server
    for seconds in range(60, 3660, 30):
        assert not g.should_apply(144, changes(opened=12), at(seconds), OTHER)
    assert g.should_apply(144, changes(opened=12), at(3660), OTHER)
    assert not g.is_known_stale(OTHER)


def test_a_stale_snapshot_must_be_served_without_a_break_to_be_trusted() -> None:
    g = guard()
    assert not g.should_apply(1000, changes(closed=500), at(0), STALE)
    assert g.should_apply(1000, changes(), at(30), GOOD)
    assert not g.should_apply(1000, changes(closed=500), at(60), STALE)
    assert g.should_apply(1000, changes(), at(1800), GOOD)  # the run is broken here
    assert not g.should_apply(1000, changes(closed=500), at(3700), STALE)
    assert g.is_known_stale(STALE)


class Recorder:
    """Feeds a guard and keeps what the poller would store for each poll."""

    def __init__(self, g: ChangeGuard) -> None:
        self.g = g
        self.history: list[tuple[str, str, datetime]] = []

    def poll(self, previous: int, change: Changes, seconds: float, snapshot: str) -> bool:
        applied = self.g.should_apply(previous, change, at(seconds), snapshot)
        self.history.append(("ok" if applied else "held", snapshot, at(seconds)))
        return applied


def restarted(history: list[tuple[str, str, datetime]]) -> ChangeGuard:
    g = guard()
    g.restore(history)
    return g


def test_a_restart_remembers_stale_snapshots() -> None:
    """#61: a frozen snapshot marked stale before a deploy stays refused after it."""
    before = Recorder(guard())
    before.poll(15351, changes(closed=4308), 0, STALE)
    before.poll(15351, changes(), 60, GOOD)

    g = restarted(before.history)
    assert g.is_known_stale(STALE)
    for seconds in range(900, 1500, 30):
        assert not g.should_apply(15351, changes(closed=4308), at(seconds), STALE)


def test_a_restart_keeps_the_hold_timer() -> None:
    """A snapshot held before a restart is confirmed on the original schedule,
    not one full window after the restart."""
    before = Recorder(guard())
    before.poll(1000, changes(closed=1000), 0, OTHER)
    before.poll(1000, changes(closed=1000), 60, OTHER)

    g = restarted(before.history)
    assert g.held_since == at(0)
    assert not g.should_apply(1000, changes(closed=1000), at(90), OTHER)
    assert g.should_apply(1000, changes(closed=1000), at(120), OTHER)


def test_a_restart_during_a_stale_hold_still_marks_it_stale_on_recovery() -> None:
    before = Recorder(guard())
    before.poll(15351, changes(closed=4308), 0, STALE)

    g = restarted(before.history)
    assert g.should_apply(15351, changes(), at(60), GOOD)  # upstream recovered
    assert g.is_known_stale(STALE)


def test_a_confirmed_change_leaves_nothing_held_or_stale_after_a_restart() -> None:
    before = Recorder(guard())
    before.poll(1000, changes(closed=1000), 0, OTHER)
    before.poll(1000, changes(closed=1000), 120, OTHER)  # confirmed and applied
    before.poll(0, changes(), 150, OTHER)

    g = restarted(before.history)
    assert g.held_since is None
    assert not g.is_known_stale(OTHER)


def test_a_restart_replays_known_stale_holds_without_restarting_the_timer() -> None:
    before = Recorder(guard())
    before.poll(15351, changes(closed=4308), 0, STALE)
    before.poll(15351, changes(), 60, GOOD)
    before.poll(15351, changes(closed=4308), 900, STALE)  # refused, never held

    g = restarted(before.history)
    assert g.held_since is None
    assert g.is_known_stale(STALE)


def test_a_restart_keeps_the_time_a_stale_snapshot_has_been_back() -> None:
    before = Recorder(guard())
    before.poll(1000, changes(closed=500), 0, OTHER)
    before.poll(1000, changes(), 30, GOOD)
    before.poll(1000, changes(closed=500), 60, OTHER)

    g = restarted(before.history)
    assert g.should_apply(1000, changes(closed=500), at(3660), OTHER)

    # Once applied it stays trusted through another restart.
    before.poll(1000, changes(closed=500), 3660, OTHER)
    assert not restarted(before.history).is_known_stale(OTHER)
