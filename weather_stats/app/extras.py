"""Statistics for any extra sensors: humidity, pressure, wind, light and whatever else is listed.

Each sensor gets the same treatment (daily mean, low and high), and some combinations give derived values:
humidity + temperature -> dew point, wind + temperature -> wind chill, light -> estimated sunshine hours.
The kind comes from the sensor's device_class in Home Assistant, or else from its unit.
"""
import math
from datetime import date
from typing import Dict, List, Optional

import db
import stats
from config import Settings

LABELS = {
    "humidity": "Luftfugtighed", "atmospheric_pressure": "Lufttryk", "pressure": "Lufttryk",
    "wind_speed": "Vind", "illuminance": "Lys", "irradiance": "Solindstråling", "temperature": "Temperatur",
    "precipitation_intensity": "Regnintensitet", "uv_index": "UV-indeks", "pm25": "Partikler (PM2,5)",
}
UNIT_KINDS = {
    "%": "humidity", "hpa": "pressure", "mbar": "pressure", "inhg": "pressure", "mmhg": "pressure",
    "m/s": "wind_speed", "km/h": "wind_speed", "mph": "wind_speed", "kn": "wind_speed",
    "lx": "illuminance", "w/m²": "irradiance", "w/m2": "irradiance", "°c": "temperature",
}
TO_KMH = {"m/s": 3.6, "km/h": 1.0, "mph": 1.609344, "kn": 1.852}
# Sunshine is officially direct sunlight above 120 W/m². From a single light sensor that can only be estimated:
SUN_IRRADIANCE = 120.0   # W/m², global irradiance
SUN_LUX = 20000.0        # lx; roughly where an overcast sky ends and sun begins


def kind_of(entity: str) -> str:
    dc = db.get_meta(f"class:{entity}")
    if dc:
        return dc
    return UNIT_KINDS.get((db.get_meta(f"unit:{entity}") or "").strip().lower(), "other")


def dew_point(temp: float, humidity: float) -> Optional[float]:
    """Magnus formula; good to a few tenths of a degree in normal weather."""
    if humidity is None or humidity <= 0 or temp is None:
        return None
    a, b = 17.62, 243.12
    g = math.log(min(humidity, 100) / 100) + a * temp / (b + temp)
    return b * g / (a - g)


def wind_chill(temp: float, wind_kmh: float) -> float:
    """The temperature it feels like in the wind (the formula DMI and others use); only below 10° in wind."""
    if temp > 10 or wind_kmh <= 4.8:
        return temp
    v = wind_kmh ** 0.16
    return 13.12 + 0.6215 * temp - 11.37 * v + 0.3965 * temp * v


def daily(hours: list) -> Dict[date, dict]:
    days: Dict[date, dict] = {}
    for hour, mean, lo, hi in hours:
        d = days.setdefault(stats.local_dt(hour).date(), {"means": [], "min": None, "max": None})
        d["means"].append(mean)
        d["min"] = lo if d["min"] is None else min(d["min"], lo)
        d["max"] = hi if d["max"] is None else max(d["max"], hi)
    return {k: {"mean": stats.avg(v["means"]), "min": v["min"], "max": v["max"]} for k, v in days.items()}


def band_card(key: str, name: str, unit: str, kind: str, days: Dict[date, dict],
              start: date, end: date, bucket: str, decimals: int = 1) -> Optional[dict]:
    inside = {d: v for d, v in days.items() if start <= d <= end}
    if not inside:
        return None
    hot = max(inside.items(), key=lambda kv: kv[1]["max"])
    cold = min(inside.items(), key=lambda kv: kv[1]["min"])
    groups: Dict[date, list] = {}
    for d in sorted(inside):
        groups.setdefault(stats.bucket_key(d, bucket), []).append(inside[d])
    rnd = lambda v: None if v is None else round(v, decimals)  # noqa: E731
    return {
        "key": key, "name": name, "unit": unit, "kind": kind, "type": "band",
        "mean": rnd(stats.avg(v["mean"] for v in inside.values())),
        "max": rnd(hot[1]["max"]), "max_date": hot[0].isoformat(),
        "min": rnd(cold[1]["min"]), "min_date": cold[0].isoformat(),
        "labels": [k.isoformat() for k in groups],
        "series_mean": [rnd(stats.avg(v["mean"] for v in g)) for g in groups.values()],
        "series_min": [rnd(min(v["min"] for v in g)) for g in groups.values()],
        "series_max": [rnd(max(v["max"] for v in g)) for g in groups.values()],
    }


def sum_card(key: str, name: str, unit: str, per_day: Dict[date, float], start: date, end: date,
             bucket: str) -> Optional[dict]:
    inside = {d: v for d, v in per_day.items() if start <= d <= end}
    if not inside:
        return None
    best = max(inside.items(), key=lambda kv: kv[1])
    groups: Dict[date, float] = {}
    for d in sorted(inside):
        k = stats.bucket_key(d, bucket)
        groups[k] = groups.get(k, 0) + inside[d]
    return {
        "key": key, "name": name, "unit": unit, "kind": "sum", "type": "sum",
        "total": round(sum(inside.values()), 1), "mean": round(sum(inside.values()) / len(inside), 1),
        "max": round(best[1], 1), "max_date": best[0].isoformat(),
        "labels": [k.isoformat() for k in groups], "series": [round(v, 1) for v in groups.values()],
    }


def cards(s: Settings, start: date, end: date, bucket: str) -> List[dict]:
    data = stats.data(s)
    temp_at = {h: mean for h, mean, _, _ in data.temp_hours}
    out = []
    for entity in s.extras:
        hours = data.extra_hours.get(entity) or []
        kind = kind_of(entity)
        unit = db.get_meta(f"unit:{entity}", "") or ""
        name = db.get_meta(f"name:{entity}") or LABELS.get(kind) or entity
        card = band_card(entity, name, unit, kind, daily(hours), start, end, bucket,
                         decimals=0 if kind in ("illuminance", "irradiance") else 1)
        if card:
            card["entity"] = entity
            out.append(card)

        if kind == "humidity" and temp_at:
            dew = [(h, dp) for h, m, _, _ in hours if h in temp_at
                   for dp in [dew_point(temp_at[h], m)] if dp is not None]
            c = band_card(f"{entity}:dew", "Dugpunkt", "°C", "dew_point",
                          daily([(h, v, v, v) for h, v in dew]), start, end, bucket)
            if c:
                out.append(c)
        if kind == "wind_speed" and temp_at:
            factor = TO_KMH.get(unit.strip().lower(), 3.6)
            felt = [(h, wind_chill(temp_at[h], m * factor)) for h, m, _, _ in hours if h in temp_at]
            c = band_card(f"{entity}:chill", "Følt temperatur", "°C", "wind_chill",
                          daily([(h, v, v, v) for h, v in felt]), start, end, bucket)
            if c:
                out.append(c)
        if kind in ("illuminance", "irradiance"):
            limit = SUN_LUX if kind == "illuminance" else SUN_IRRADIANCE
            per_day: Dict[date, float] = {}
            for h, m, _, _ in hours:
                d = stats.local_dt(h).date()
                per_day[d] = per_day.get(d, 0) + (1 if m >= limit else 0)
            c = sum_card(f"{entity}:sun", "Solskinstimer (skøn)", "timer", per_day, start, end, bucket)
            if c:
                out.append(c)
    return out
