"""Sends results back to Home Assistant: sensor.weather_stats_* and weather_stats_record events.

Sensors are set through the REST API (POST /api/states/...). Home Assistant forgets such states when it
restarts, so they are sent again every few minutes. Events are fired once per kind and day; what has been
fired is remembered in the database, so a restart doesn't repeat them.
"""
import asyncio
import logging
import time
from datetime import date, timedelta
from typing import List, Optional

import db
import stats
from config import Settings

log = logging.getLogger("publisher")

EVERY = 300
EVENT_TYPE = "weather_stats_record"
MIN_DAYS_FOR_YEAR_RECORD = 30    # "warmest day of the year" means little on 3 January
MIN_DAYS_FOR_ALLTIME = 365
MIN_RAIN_RECORD_MM = 5.0


def season_start(today: date) -> date:
    """Frost seasons run from 1 July, so a winter isn't split in two."""
    return date(today.year if today.month >= 7 else today.year - 1, 7, 1)


def sensors(s: Settings, now: float) -> List[dict]:
    d = stats.data(s)
    today = date.fromtimestamp(now)
    out = []

    def add(key, name, state, unit=None, icon=None, device_class=None, **attrs):
        out.append({"entity_id": f"sensor.weather_stats_{key}", "state": state, "attributes": {
            k: v for k, v in {"friendly_name": f"Vejrstatistik {name}", "unit_of_measurement": unit, "icon": icon,
                              "device_class": device_class, "state_class": "measurement" if state is not None else None,
                              **attrs}.items() if v is not None}})

    if s.rain_entity:
        current_hour = int(now // 3600 * 3600)
        last24 = sum(mm for h, mm in d.rain_hours if h > current_hour - 24 * 3600)
        add("rain_24h", "nedbør seneste 24 timer", round(last24, 1), "mm", "mdi:weather-pouring", "precipitation")
        week = stats.period(d.between(today - timedelta(days=6), today), s)
        add("rain_7d", "nedbør seneste 7 dage", week["rain"], "mm", "mdi:weather-rainy", "precipitation")
        month = stats.period(d.between(today.replace(day=1), today), s)
        last_month = stats.period(d.between(stats.shift_year(today.replace(day=1), -1), stats.shift_year(today, -1)), s)
        add("rain_month", "nedbør denne måned", month["rain"], "mm", "mdi:weather-rainy", "precipitation",
            rain_days=month["rain_days"], same_period_last_year=last_month["rain"])
        year = stats.period(d.between(date(today.year, 1, 1), today), s)
        last_year = stats.period(d.between(date(today.year - 1, 1, 1), stats.shift_year(today, -1)), s)
        add("rain_year", "nedbør i år", year["rain"], "mm", "mdi:weather-rainy", "precipitation",
            rain_days=year["rain_days"], same_period_last_year=last_year["rain"])
        known = [x for x in d.days if x["rain"] is not None and x["d"] <= today]
        last_wet = next((x for x in reversed(known) if x["rain"] >= s.rain_day_mm), None)
        add("days_since_rain", "dage siden regn", (today - last_wet["d"]).days if last_wet else None, "dage",
            "mdi:weather-sunny", last_rain_day=last_wet["date"] if last_wet else None, threshold_mm=s.rain_day_mm)

    if s.temperature_entity:
        i = d.index.get(today)
        add("temp_mean_today", "middeltemperatur i dag", stats.r1(d.days[i]["tmean"]) if i is not None else None,
            "°C", "mdi:thermometer", "temperature")
        add("temp_deviation_month", "afvigelse denne måned", month_deviation(s, today), "°C", "mdi:thermometer-lines",
            description="Månedens middeltemperatur indtil nu minus samme dage i tidligere år")
        month = stats.period(d.between(today.replace(day=1), today), s)
        year = stats.period(d.between(date(today.year, 1, 1), today), s)
        add("degree_days_month", "graddage denne måned", month["degree_days"], "graddage", "mdi:radiator",
            base=s.heating_base)
        add("degree_days_year", "graddage i år", year["degree_days"], "graddage", "mdi:radiator", base=s.heating_base)
        add("temp_max_year", "årets højeste", year["max"], "°C", "mdi:thermometer-high", "temperature",
            date=year["max_date"])
        add("temp_min_year", "årets laveste", year["min"], "°C", "mdi:thermometer-low", "temperature",
            date=year["min_date"])
        season = stats.period(d.between(season_start(today), today), s)
        add("frost_nights_season", "frostnætter denne vinter", season["frost_days"], "nætter", "mdi:snowflake",
            since=season_start(today).isoformat())
    return out


def month_deviation(s: Settings, today: date) -> Optional[float]:
    """This month so far against the same days of the month in earlier years."""
    d = stats.data(s)
    mine = stats.period(d.between(today.replace(day=1), today), s)
    others = []
    for years_back in range(1, 50):
        start = stats.shift_year(today.replace(day=1), -years_back)
        if d.first is None or start < d.first:
            break
        p = stats.period(d.between(start, stats.shift_year(today, -years_back)), s)
        if p["mean"] is not None and p["temp_days"] >= 0.8 * today.day:
            others.append(p["mean"])
    if mine["mean"] is None or not others:
        return None
    return round(mine["mean"] - sum(others) / len(others), 1)


# --- records ---------------------------------------------------------------------------------------

def records_today(s: Settings, today: date) -> List[dict]:
    """New records set today. Only the biggest of each kind: an all-time record is also a year record."""
    d = stats.data(s)
    i = d.index.get(today)
    if i is None:
        return []
    x = d.days[i]
    earlier = d.days[:i]
    this_year = [e for e in earlier if e["d"].year == today.year]
    out = []

    def check(kind, value, key, better, unit, text_year, text_all, minimum=None):
        if value is None or (minimum is not None and value < minimum):
            return
        known_all = [e for e in earlier if e[key] is not None]
        known_year = [e for e in this_year if e[key] is not None]
        for scope, rows, need, text in (("alltime", known_all, MIN_DAYS_FOR_ALLTIME, text_all),
                                        ("year", known_year, MIN_DAYS_FOR_YEAR_RECORD, text_year)):
            if len(rows) < need:
                continue
            prev = max(rows, key=lambda e: e[key]) if better == "high" else min(rows, key=lambda e: e[key])
            if (value > prev[key]) if better == "high" else (value < prev[key]):
                out.append({"kind": f"{scope}_{kind}", "value": round(value, 1), "unit": unit, "date": today.isoformat(),
                            "previous": {"value": round(prev[key], 1), "date": prev["date"]},
                            "text": text.format(v=stats.fmt_num(value), p=stats.fmt_num(prev[key]))})
                return

    check("warmest", x["tmax"], "tmax", "high", "°C",
          "Årets varmeste dag: {v}° (før {p}°)", "Varmeste dag i målingerne: {v}° (før {p}°)")
    check("coldest", x["tmin"], "tmin", "low", "°C",
          "Årets koldeste nat: {v}° (før {p}°)", "Koldeste nat i målingerne: {v}° (før {p}°)")
    check("wettest", x["rain"], "rain", "high", "mm",
          "Årets vådeste dag: {v} mm (før {p} mm)", "Vådeste dag i målingerne: {v} mm (før {p} mm)",
          minimum=MIN_RAIN_RECORD_MM)

    start = season_start(today)
    if x["tmin"] is not None and x["tmin"] < 0 and d.first is not None and d.first <= start:
        season = [e for e in earlier if e["d"] >= start and e["tmin"] is not None]
        if not any(e["tmin"] < 0 for e in season):
            out.append({"kind": "first_frost", "value": round(x["tmin"], 1), "unit": "°C", "date": today.isoformat(),
                        "previous": None, "text": f"Sæsonens første frost: {stats.fmt_num(x['tmin'])}°"})
    return out


def event_key(e: dict) -> str:
    return f"event:{e['kind']}:{e['date']}"


def new_events(s: Settings, today: date) -> List[dict]:
    """Records not fired before."""
    return [e for e in records_today(s, today) if db.get_meta(event_key(e)) is None]


class Publisher:
    def __init__(self, settings: Settings, client=None):
        self.settings = settings
        self.client = client
        self.last_error: Optional[str] = None
        self.last_publish: Optional[float] = None

    async def run(self) -> None:
        import httpx

        headers = {"Authorization": f"Bearer {self.settings.ha_token}"}
        async with httpx.AsyncClient(base_url=self.settings.api_url, headers=headers, timeout=20) as client:
            self.client = client
            await asyncio.sleep(60)  # let the collector catch up first
            while True:
                try:
                    await self.publish_once(time.time())
                    self.last_error = None
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    self.last_error = str(e) or type(e).__name__
                    log.warning("could not update Home Assistant: %s", self.last_error)
                await asyncio.sleep(EVERY)

    async def publish_once(self, now: float) -> None:
        if self.settings.publish_sensors:
            for sensor in sensors(self.settings, now):
                state = "unknown" if sensor["state"] is None else sensor["state"]
                r = await self.client.post(f"/states/{sensor['entity_id']}",
                                           json={"state": state, "attributes": sensor["attributes"]})
                r.raise_for_status()
        if self.settings.fire_events:
            for event in new_events(self.settings, date.fromtimestamp(now)):
                r = await self.client.post(f"/events/{EVENT_TYPE}", json=event)
                r.raise_for_status()
                db.set_meta(event_key(event), event["value"])  # only once Home Assistant has it
                log.info("record: %s", event["text"])
        self.last_publish = now
