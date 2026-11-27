"""Extra sensors, sensors and events sent to Home Assistant, and the year's weather."""
import asyncio
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import db
import extras
import main
import publisher
import stats
from config import Settings, load_settings

TODAY = date.today()


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


# --- extra sensors ---------------------------------------------------------------------------------

def test_extra_sensors_get_cards_and_derived_values(client):
    cards = client.get(f"/api/extras?start={TODAY - timedelta(days=29)}&bucket=week").json()
    names = [c["name"] for c in cards]
    for expected in ("Ude fugtighed", "Dugpunkt", "Lufttryk", "Vindhastighed", "Følt temperatur", "Lys ude",
                     "Solskinstimer (skøn)"):
        assert expected in names
    for c in cards:
        if c["type"] == "band":
            assert c["min"] <= c["mean"] <= c["max"] and len(c["labels"]) == len(c["series_mean"])
        else:
            assert c["total"] >= c["max"] >= 0


def test_extras_page_works_for_every_bucket(client):
    for bucket in ("day", "week", "month"):
        assert client.get(f"/api/extras?bucket={bucket}").status_code == 200


def test_dew_point_and_wind_chill():
    assert extras.dew_point(20, 50) == pytest.approx(9.3, abs=0.1)
    assert extras.dew_point(10, 100) == pytest.approx(10, abs=0.01)
    assert extras.dew_point(10, 0) is None
    assert extras.wind_chill(0, 20) == pytest.approx(-5.2, abs=0.1)
    assert extras.wind_chill(15, 40) == 15  # too warm for wind chill
    assert extras.wind_chill(-5, 3) == -5   # too little wind


def test_kind_comes_from_device_class_or_unit():
    db.set_meta("unit:sensor.test_kind_unit", "hPa")
    assert extras.kind_of("sensor.test_kind_unit") == "pressure"
    db.set_meta("class:sensor.test_kind_unit", "atmospheric_pressure")
    assert extras.kind_of("sensor.test_kind_unit") == "atmospheric_pressure"
    assert extras.kind_of("sensor.test_kind_none") == "other"


def test_settings_for_extra_sensors(monkeypatch):
    monkeypatch.setenv("EXTRA_SENSORS", "sensor.a, sensor.b,,sensor.a,sensor.ude_ude_temperatur")
    monkeypatch.setenv("PUBLISH_SENSORS", "false")
    s = load_settings()
    assert s.extras == ["sensor.a", "sensor.b"]  # duplicates and the main sensors are left out
    assert s.publish_sensors is False and s.fire_events is True
    assert s.all_entities[:2] == ["sensor.ude_ude_temperatur", "sensor.regn_idag_stampe"]


# --- sensors in Home Assistant ---------------------------------------------------------------------

def test_sensors_for_home_assistant(client):
    sensors = {x["entity_id"]: x for x in client.get("/api/sensors").json()}
    for key in ("rain_24h", "rain_7d", "rain_month", "rain_year", "days_since_rain", "temp_mean_today",
                "temp_deviation_month", "degree_days_month", "degree_days_year", "temp_max_year", "temp_min_year",
                "frost_nights_season"):
        assert f"sensor.weather_stats_{key}" in sensors
    month = sensors["sensor.weather_stats_rain_month"]
    assert month["attributes"]["unit_of_measurement"] == "mm"
    assert month["attributes"]["friendly_name"].startswith("Vejrstatistik")
    assert sensors["sensor.weather_stats_rain_year"]["state"] >= month["state"]


# --- records and events ----------------------------------------------------------------------------

def make_days(prefix: str, temps: list, end: date) -> Settings:
    """One hourly row per day at noon, so each day's min = max = mean = the given temperature."""
    entity = f"sensor.{prefix}_temp"
    start = end - timedelta(days=len(temps) - 1)
    rows = []
    for i, t in enumerate(temps):
        noon = int(datetime.combine(start + timedelta(days=i), datetime.min.time()).timestamp()) + 12 * 3600
        rows.append((noon, t, t, t))
    db.add_hourly(entity, rows)
    return Settings(temperature_entity=entity, rain_entity="")


def test_all_time_record_beats_the_year_record():
    s = make_days("test_alltime", [10.0] * 400 + [30.0], TODAY)
    kinds = [e["kind"] for e in publisher.records_today(s, TODAY)]
    assert "alltime_warmest" in kinds and "year_warmest" not in kinds


def test_no_records_without_enough_history():
    s = make_days("test_short", [10.0] * 10 + [30.0], TODAY)
    assert publisher.records_today(s, TODAY) == []


def test_first_frost_of_the_season():
    end = date(2021, 11, 20)
    s = make_days("test_frost", [8.0] * 200 + [-1.5], end)
    assert [e["kind"] for e in publisher.records_today(s, end) if e["kind"] == "first_frost"] == ["first_frost"]
    s2 = make_days("test_frost2", [8.0] * 100 + [-2.0] + [8.0] * 99 + [-1.5], end)
    assert not [e for e in publisher.records_today(s2, end) if e["kind"] == "first_frost"]


class FakeHA:
    def __init__(self, fail=False):
        self.fail, self.posts = fail, []

    async def post(self, path, json):
        self.posts.append((path, json))
        if self.fail and path.startswith("/events/"):
            raise RuntimeError("Home Assistant is down")
        return type("R", (), {"raise_for_status": lambda self: None})()


def test_events_are_sent_once_and_only_marked_when_home_assistant_got_them():
    s = make_days("test_events", [10.0] * 400 + [31.0], TODAY)
    s.publish_sensors = False
    failing = FakeHA(fail=True)
    with pytest.raises(RuntimeError):
        asyncio.run(publisher.Publisher(s, failing).publish_once(datetime.now().timestamp()))
    assert publisher.new_events(s, TODAY), "a failed send must be tried again"

    ok = FakeHA()
    asyncio.run(publisher.Publisher(s, ok).publish_once(datetime.now().timestamp()))
    assert [p for p, _ in ok.posts] == [f"/events/{publisher.EVENT_TYPE}"]
    assert ok.posts[0][1]["kind"] == "alltime_warmest" and ok.posts[0][1]["previous"]["value"] == 10.0

    again = FakeHA()
    asyncio.run(publisher.Publisher(s, again).publish_once(datetime.now().timestamp()))
    assert again.posts == []


def test_sensors_are_posted_as_states():
    s = Settings(temperature_entity=main.settings.temperature_entity, rain_entity=main.settings.rain_entity,
                 fire_events=False)
    fake = FakeHA()
    asyncio.run(publisher.Publisher(s, fake).publish_once(datetime.now().timestamp()))
    paths = [p for p, _ in fake.posts]
    assert "/states/sensor.weather_stats_rain_month" in paths
    assert all(isinstance(body["state"], (int, float, str)) for _, body in fake.posts)


# --- the year's weather ----------------------------------------------------------------------------

def test_wrapped_answers_for_every_year(client):
    years = client.get("/api/wrapped").json()["years"]
    assert years
    for year in years:
        w = client.get(f"/api/wrapped?year={year}").json()
        assert w["year"] == year and w["stripes"] and w["max"] >= w["min"]


def test_wrapped_only_compares_with_a_complete_year_before(client):
    """Regression: a first year that started in May was compared as if it were a whole year."""
    first = stats.data(main.settings).first
    w = client.get(f"/api/wrapped?year={first.year + 1}").json()
    if first.month > 1 or first.day > 1:
        assert all(v is None for v in w["previous"].values())


def test_persona():
    import wrapped

    assert wrapped.persona(1.0, 20)["title"] == "Et lunt og vådt år"
    assert wrapped.persona(-0.8, -30)["title"] == "Et koldt og tørt år"
    assert wrapped.persona(0.1, None)["title"] == "Et helt almindeligt år"
    assert wrapped.persona(None, None) is None
