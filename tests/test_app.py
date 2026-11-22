"""Checks that run on every push, so a broken version never reaches Home Assistant's store.

Home Assistant is replaced by a small fake that answers like the real websocket API.
"""
import asyncio
import json
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import collector
import db
import ha
import main
import stats
from config import Settings, load_settings


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


TODAY = date.today()
ENDPOINTS = [
    "meta", "now", "latest", "summary", "timeline?bucket=day", "timeline?bucket=week", "timeline?bucket=month",
    "hours", "records", "insights", "calendar", f"calendar?year={TODAY.year - 1}", "months", "years",
    f"day?date={TODAY - timedelta(days=1)}", f"day?date={TODAY - timedelta(days=200)}", "export.csv",
]


@pytest.mark.parametrize("path", ENDPOINTS)
def test_endpoint_answers(client, path):
    r = client.get(f"/api/{path}")
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("days", [1, 7, 30, 365, 5000])
def test_every_range_works(client, days):
    start = TODAY - timedelta(days=days - 1)
    for path in ("summary", "insights", "records", "hours", "timeline?bucket=week"):
        sep = "&" if "?" in path else "?"
        assert client.get(f"/api/{path}{sep}start={start}&end={TODAY}").status_code == 200, path


def test_range_before_any_data_is_empty_not_an_error(client):
    r = client.get("/api/summary?start=1990-01-01&end=1990-12-31").json()
    assert r["mean"] is None and r["rain"] is None and r["previous"]["days"] == 0


def test_bad_dates_are_rejected(client):
    assert client.get("/api/summary?start=igaar").status_code == 422
    assert client.get(f"/api/summary?start={TODAY}&end={TODAY - timedelta(days=3)}").status_code == 422


def test_page_and_assets(client):
    assert "Vejrstatistik" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200


def test_unknown_day_is_404(client):
    assert client.get("/api/day?date=1990-01-01").status_code == 404


def test_csv_export_opens_in_danish_excel(client):
    text = client.get(f"/api/export.csv?start={TODAY - timedelta(days=6)}").text
    lines = text.strip().splitlines()
    assert lines[0] == "﻿dato;middel °C;min °C;maks °C;nedbør mm"
    assert len(lines) == 8 and "," in lines[1] and "." not in lines[1].split(";", 1)[1]


def test_years_keep_monthly_values_next_to_the_totals(client):
    """Regression: the year's total rain once replaced the list of monthly rain."""
    y = client.get("/api/years").json()
    for year in y["years"]:
        assert len(year["month_temp"]) == 12 and len(year["month_rain"]) == 12
        assert isinstance(year["rain"], (int, float))
        assert abs(sum(v or 0 for v in year["month_rain"]) - year["rain"]) < 1


def test_day_page_has_24_hours_and_raw_readings(client):
    d = client.get(f"/api/day?date={TODAY - timedelta(days=1)}").json()
    assert len(d["temp_mean"]) == 24 and len(d["rain"]) == 24
    assert d["samples"], "the demo has raw readings for the last three days"
    assert d["same_day"], "and earlier years for the same date"


def test_summary_counts_add_up(client):
    s = client.get(f"/api/summary?start={TODAY - timedelta(days=364)}").json()
    assert s["rain_days"] + s["dry_days"] == s["rain_days_known"]
    assert s["min"] <= s["mean"] <= s["max"]
    assert s["frost_days"] >= s["ice_days"]


# --- rain ------------------------------------------------------------------------------------------

def test_rain_today_sensor_reset_at_midnight_is_not_negative_rain():
    rows = [(0, 0.0), (1, 2.0), (2, 5.0), (3, 0.0), (4, 1.0)]
    assert stats.rain_increments(rows) == [(0, 0.0), (1, 2.0), (2, 3.0), (3, 0.0), (4, 1.0)]


def test_rain_counter_that_only_grows():
    rows = [(0, 100.0), (1, 100.0), (2, 102.5), (3, 103.0)]
    assert [mm for _, mm in stats.rain_increments(rows)] == [0.0, 0.0, 2.5, 0.5]


def test_rain_reset_with_new_rain_in_the_same_hour_counts_the_new_rain():
    assert stats.rain_increments([(0, 5.0), (1, 0.6)])[1] == (1, 0.6)


def test_tiny_drops_are_noise_not_resets():
    assert [mm for _, mm in stats.rain_increments([(0, 4.0), (1, 3.98), (2, 4.2)])] == [0.0, 0.0, pytest.approx(0.22)]


def test_streak():
    days = [{"date": str(i), "v": v} for i, v in enumerate([1, 1, 0, 1, 1, 1, 0, 1])]
    s = stats.streak(days, lambda d: d["v"] == 1)
    assert (s["length"], s["start"], s["end"], s["current"]) == (3, "3", "5", 1)


# --- storage ---------------------------------------------------------------------------------------

def test_recorder_hours_win_over_samples():
    e = "sensor.test_precedence"
    hour = 3600 * 1000
    db.add_samples(e, [(hour + 60, 10.0), (hour + 120, 12.0)])
    assert db.query("SELECT mean, source FROM hourly WHERE entity=?", (e,)) == [{"mean": 11.0, "source": "samples"}]
    db.add_hourly(e, [(hour, 11.5, 9.0, 13.0)])
    db.add_samples(e, [(hour + 180, 20.0)])  # a late sample must not overwrite the recorder's summary
    assert db.query("SELECT mean, max, source FROM hourly WHERE entity=?", (e,)) == [
        {"mean": 11.5, "max": 13.0, "source": "recorder"}]


def test_a_quiet_sensor_carries_its_value_into_the_next_hour():
    e = "sensor.test_carry"
    base = 3600 * 2000
    db.add_samples(e, [(base + 100, 5.0), (base + 3600 + 1800, 7.0)])
    second = db.query("SELECT min, max FROM hourly WHERE entity=? AND hour=?", (e, base + 3600))[0]
    assert (second["min"], second["max"]) == (5.0, 7.0)


def test_duplicate_samples_are_ignored():
    e = "sensor.test_dupe"
    assert db.add_samples(e, [(1000.0, 1.0)]) == 1
    assert db.add_samples(e, [(1000.0, 1.0)]) == 0


def test_rain_day_follows_local_midnight():
    """A 'rain today' sensor in hourly rows: each local day gets what fell that day."""
    temp, rain = "sensor.test_day_temp", "sensor.test_day_rain"
    midnight = int(datetime.combine(date(2020, 6, 1), datetime.min.time()).timestamp())
    rows = []
    for h in range(48):
        value = (0.0 if h < 10 else 3.0) if h < 24 else (1.5 if h >= 30 else 0.0)
        rows.append((midnight + h * 3600, value, value, value))
    db.add_hourly(rain, rows)
    db.add_hourly(temp, [(midnight + h * 3600, 15.0, 14.0, 16.0) for h in range(48)])
    d = stats.Data(Settings(temperature_entity=temp, rain_entity=rain))
    assert [(x["date"], x["rain"]) for x in d.days] == [("2020-06-01", 3.0), ("2020-06-02", 1.5)]
    assert d.days[0]["tmin"] == 14.0 and d.days[0]["tmax"] == 16.0


# --- Home Assistant messages -----------------------------------------------------------------------

def test_parse_statistics_handles_milliseconds_iso_and_total_sensors():
    rows = ha.parse_statistics([
        {"start": 1700000000000, "mean": 5.0, "min": 4.0, "max": 6.0},
        {"start": "2023-11-14T23:00:00+00:00", "state": 2.5},
        {"start": 1700007200.0, "mean": None, "min": None, "max": None, "state": None},
    ])
    assert rows[0] == (1699999200, 5.0, 4.0, 6.0)
    assert rows[1] == (1700002800, 2.5, 2.5, 2.5)
    assert rows[2][1:] == (None, None, None)  # dropped by db.add_hourly


def test_parse_history_skips_unavailable():
    items = [{"s": "4.2", "lu": 1700000000.5}, {"s": "unavailable", "lu": 1700000060}, {"s": "4.4", "lc": 1700000120}]
    assert ha.parse_history(items) == [(1700000000.5, 4.2), (1700000120.0, 4.4)]


def test_parse_entities_event():
    first = ha.parse_entities_event({"a": {"sensor.t": {"s": "3.1", "a": {"unit_of_measurement": "°C"}, "lc": 1.0}}}, 99)
    assert first[0]["value"] == 3.1 and first[0]["attributes"]["unit_of_measurement"] == "°C" and first[0]["ts"] == 1.0
    change = ha.parse_entities_event({"c": {"sensor.t": {"+": {"s": "3.3", "lc": 2.0}}}}, 99)
    assert change[0]["value"] == 3.3 and change[0]["ts"] == 2.0
    assert ha.parse_entities_event({"c": {"sensor.t": {"+": {"a": {"x": 1}}}}}, 99) == []
    assert ha.parse_entities_event({"c": {"sensor.t": {"+": {"s": "unknown"}}}}, 99)[0]["value"] is None


@pytest.mark.parametrize("url, expected", [
    ("http://supervisor/core", "ws://supervisor/core/websocket"),
    ("http://homeassistant.local:8123", "ws://homeassistant.local:8123/api/websocket"),
    ("https://ha.example.org", "wss://ha.example.org/api/websocket"),
])
def test_websocket_url(url, expected):
    assert Settings(ha_url=url, ha_token="x").ws_url == expected


def test_settings_from_options_and_supervisor(monkeypatch, tmp_path):
    (tmp_path / "options.json").write_text(json.dumps({"temperature_entity": "sensor.a", "rain_entity": "",
                                                       "rain_day_mm": 0.5}), encoding="utf-8")
    monkeypatch.setattr("config.DATA_DIR", tmp_path)
    monkeypatch.setenv("SUPERVISOR_TOKEN", "tok")
    s = load_settings()
    assert (s.temperature_entity, s.rain_entity, s.rain_day_mm) == ("sensor.a", "sensor.regn_idag_stampe", 0.5)
    assert s.ha_url == "http://supervisor/core" and s.ha_token == "tok" and s.collector_enabled


# --- the collector against a fake Home Assistant ---------------------------------------------------

class FakeHA:
    def __init__(self, stats_rows, history_rows):
        self.stats_rows, self.history_rows, self.calls = stats_rows, history_rows, []

    async def statistics(self, entities, start):
        self.calls.append(("statistics", entities[0], start))
        return {entities[0]: self.stats_rows}

    async def history(self, entities, start):
        self.calls.append(("history", entities[0], start))
        return {entities[0]: self.history_rows}


def test_collector_backfills_and_follows_live_values():
    s = Settings(temperature_entity="sensor.test_live", rain_entity="", ha_url="http://x", ha_token="t")
    c = collector.Collector(s)
    now = int(datetime.now().timestamp()) // 3600 * 3600
    fake = FakeHA([{"start": (now - 7200) * 1000, "mean": 3.0, "min": 2.0, "max": 4.0}],
                  [{"s": "3.5", "lu": now - 600}])
    asyncio.run(c.sync(fake))
    assert db.last_recorder_hour("sensor.test_live") == now - 7200
    assert db.last_sample_ts("sensor.test_live") == now - 600

    asyncio.run(c.sync(fake))  # the next sync only asks for what is new
    assert fake.calls[-2] == ("statistics", "sensor.test_live", now - 3600)
    assert fake.calls[-1] == ("history", "sensor.test_live", now - 600)

    c.on_event({"a": {"sensor.test_live": {"s": "4.1", "lc": now - 30, "a": {"unit_of_measurement": "°C",
                                                                              "friendly_name": "Ude"}}}})
    assert c.state.current["sensor.test_live"]["value"] == 4.1
    assert db.get_meta("name:sensor.test_live") == "Ude"
    n = stats.now(s, c.state.current, now)
    assert n["temperature"]["value"] == 4.1 and n["temperature"]["name"] == "Ude"


def test_websocket_client_against_a_fake_home_assistant():
    import websockets

    async def fake_ha(ws):
        await ws.send(json.dumps({"type": "auth_required"}))
        auth = json.loads(await ws.recv())
        if auth.get("access_token") != "secret":
            await ws.send(json.dumps({"type": "auth_invalid", "message": "Invalid access token"}))
            return
        await ws.send(json.dumps({"type": "auth_ok"}))
        async for raw in ws:
            msg = json.loads(raw)
            if msg["type"] == "recorder/statistics_during_period":
                await ws.send(json.dumps({"id": msg["id"], "type": "result", "success": True,
                                          "result": {msg["statistic_ids"][0]: [{"start": 3600000, "mean": 1.0}]}}))
            elif msg["type"] == "subscribe_entities":
                await ws.send(json.dumps({"id": msg["id"], "type": "result", "success": True, "result": None}))
                await ws.send(json.dumps({"id": msg["id"], "type": "event", "event": {"a": {"sensor.x": {"s": "2"}}}}))
            else:
                await ws.send(json.dumps({"id": msg["id"], "type": "result", "success": False,
                                          "error": {"code": "unknown_command", "message": "Unknown command."}}))

    async def run():
        async with websockets.serve(fake_ha, "127.0.0.1", 0) as server:
            url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            bad = ha.HAClient(url, "wrong")
            with pytest.raises(ha.HAError, match="afviste"):
                await bad.connect()
            await bad.close()

            client = ha.HAClient(url, "secret")
            await client.connect()
            assert (await client.statistics(["sensor.x"], 0)) == {"sensor.x": [{"start": 3600000, "mean": 1.0}]}
            with pytest.raises(ha.HAError, match="unknown_command"):
                await client.call({"type": "nope"})
            events = []
            await client.subscribe({"type": "subscribe_entities", "entity_ids": ["sensor.x"]}, events.append)
            for _ in range(50):
                if events:
                    break
                await asyncio.sleep(0.02)
            assert events == [{"a": {"sensor.x": {"s": "2"}}}]
            await client.close()

    asyncio.run(run())


# --- the add-on configuration ----------------------------------------------------------------------

def test_every_user_can_open_the_panel():
    """Regression: without panel_admin: false, Home Assistant only shows the panel to administrators."""
    from pathlib import Path

    config = (Path(__file__).resolve().parent.parent / "weather_stats" / "config.yaml").read_text(encoding="utf-8")
    assert "\npanel_admin: false\n" in config
