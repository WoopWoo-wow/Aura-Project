from main import num, compute_bedtime, get_weather_temp, HOT_NIGHT_C, HUMID_NIGHT_PCT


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


def test_weather_without_opted_in_location_is_not_live():
    assert get_weather_temp(None, None) == (30.0, False)


def test_weather_uses_the_supplied_coordinates(monkeypatch):
    from main import httpx

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"current": {"temperature_2m": 27.5}}

    def fake_get(url, *, params, timeout):
        assert params["latitude"] == 7.1
        assert params["longitude"] == 125.6
        return Response()

    monkeypatch.setattr(httpx, "get", fake_get)
    assert get_weather_temp(7.1, 125.6) == (27.5, True)