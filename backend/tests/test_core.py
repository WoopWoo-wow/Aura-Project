from main import num, compute_bedtime, HOT_NIGHT_C, HUMID_NIGHT_PCT


def test_num_rounds_to_one_decimal():
    assert num(6.456) == 6.5
    assert num("7.04") == 7.0


def test_num_keeps_none():
    assert num(None) is None


def test_bedtime_no_debt_no_heat():
    r = compute_bedtime("07:00", 8.0, 0, None, None)
    assert r["bedtime"] == "23:00"
    assert r["debt_adjustment_min"] == 0
    assert r["hot_humid_night"] is False


def test_bedtime_debt_adds_up_to_one_hour():
    r = compute_bedtime("07:00", 8.0, 20, None, None)
    assert r["debt_adjustment_min"] == 60
    assert r["bedtime"] == "22:00"


def test_bedtime_hot_humid_night_adds_30_min():
    r = compute_bedtime("07:00", 8.0, 0, HOT_NIGHT_C, HUMID_NIGHT_PCT)
    assert r["hot_humid_night"] is True
    assert r["heat_adjustment_min"] == 30
    assert r["bedtime"] == "22:30"