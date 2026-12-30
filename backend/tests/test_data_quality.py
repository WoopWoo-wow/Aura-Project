import pytest


def validate_checkin(hours_slept, sleep_quality, study_hours, screen_time,
                     caffeine_cups, temperature_c=None):
    errors = []
    if hours_slept is None or not 0 <= hours_slept <= 24:
        errors.append("hours_slept")
    if sleep_quality is not None and not 1 <= sleep_quality <= 10:
        errors.append("sleep_quality")
    if study_hours is not None and not 0 <= study_hours <= 24:
        errors.append("study_hours")
    if screen_time is not None and not 0 <= screen_time <= 24:
        errors.append("screen_time")
    if caffeine_cups is None or not 0 <= caffeine_cups <= 20:
        errors.append("caffeine_cups")
    if temperature_c is not None and not 10 <= temperature_c <= 45:
        errors.append("temperature_c")
    return errors


@pytest.mark.parametrize(
    ("field_values", "expected"),
    [
        ((7, 7, 5, 4, 2), []),
        ((-1, 7, 5, 4, 2), ["hours_slept"]),
        ((25, 11, 25, -1, 21), [
            "hours_slept",
            "sleep_quality",
            "study_hours",
            "screen_time",
            "caffeine_cups",
        ]),
        ((7, 7, 5, 4, 2, 9), ["temperature_c"]),
    ],
)
def test_checkin_range_validation(field_values, expected):
    assert validate_checkin(*field_values) == expected
