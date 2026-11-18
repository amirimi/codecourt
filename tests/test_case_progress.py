from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from app.case_progress import local_date, next_case, parse_zone, streak_length
from app.practice import find_journey


LOS_ANGELES = ZoneInfo("America/Los_Angeles")
TOKYO = ZoneInfo("Asia/Tokyo")


def test_an_unknown_or_missing_timezone_reads_as_utc():
    assert parse_zone(None) == ZoneInfo("UTC")
    assert parse_zone("Mars/Olympus_Mons") == ZoneInfo("UTC")
    assert parse_zone("../../etc/passwd") == ZoneInfo("UTC")
    assert parse_zone("America/Los_Angeles") == LOS_ANGELES


def test_two_instants_either_side_of_local_midnight_land_on_consecutive_local_days():
    late = datetime(2026, 3, 11, 6, 30, tzinfo=timezone.utc)
    early = datetime(2026, 3, 11, 7, 30, tzinfo=timezone.utc)
    assert local_date(late, LOS_ANGELES) == date(2026, 3, 10)
    assert local_date(early, LOS_ANGELES) == date(2026, 3, 11)
    assert local_date(late, TOKYO) == date(2026, 3, 11)
    assert local_date(early, TOKYO) == date(2026, 3, 11)


def test_a_streak_counts_consecutive_days_ending_today():
    days = {date(2026, 3, 8), date(2026, 3, 9), date(2026, 3, 10)}
    assert streak_length(days, date(2026, 3, 10)) == 3


def test_a_streak_survives_until_today_ends():
    days = {date(2026, 3, 9), date(2026, 3, 10)}
    assert streak_length(days, date(2026, 3, 11)) == 2


def test_a_missed_day_resets_the_streak():
    days = {date(2026, 3, 7), date(2026, 3, 8), date(2026, 3, 10)}
    assert streak_length(days, date(2026, 3, 10)) == 1
    assert streak_length(days, date(2026, 3, 12)) == 0
    assert streak_length(set(), date(2026, 3, 12)) == 0


def test_the_next_case_follows_the_current_one_and_then_wraps_to_the_first_left():
    journey = find_journey("cancel-cleanly")
    keys = [case.key for case in journey.cases]
    assert next_case(journey, frozenset(), None).key == keys[0]
    assert next_case(journey, frozenset({keys[0]}), None).key == keys[1]
    assert next_case(journey, frozenset({keys[0], keys[2]}), keys[2]).key == keys[3]
    assert next_case(journey, frozenset(keys[1:]), keys[4]).key == keys[0]
    assert next_case(journey, frozenset(keys), keys[4]) is None
