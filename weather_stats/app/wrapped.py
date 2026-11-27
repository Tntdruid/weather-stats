"""The year's weather: a summary of one year, compared with your own average and the year before."""
from datetime import date
from typing import Optional

import extras
import stats
from config import Settings


def years_available(s: Settings) -> list:
    counts: dict = {}
    for x in stats.data(s).days:
        if x["tmean"] is not None or x["rain"] is not None:
            counts[x["d"].year] = counts.get(x["d"].year, 0) + 1
    return sorted((y for y, n in counts.items() if n >= 30), reverse=True)


def normal(s: Settings) -> dict:
    """Your own average year, from the complete months measured. None where a month is missing."""
    n = stats.years(s)["normal"]
    temp = n["temp"] if all(v is not None for v in n["temp"]) else None
    rain = n["rain"] if all(v is not None for v in n["rain"]) else None
    return {"temp": round(sum(temp) / 12, 1) if temp else None, "rain": round(sum(rain)) if rain else None,
            "years": n["years"]}


def persona(temp_dev: Optional[float], rain_pct: Optional[float]) -> Optional[dict]:
    if temp_dev is None and rain_pct is None:
        return None
    t = None if temp_dev is None else "varmt" if temp_dev >= 0.5 else "koldt" if temp_dev <= -0.5 else "normalt"
    r = None if rain_pct is None else "vådt" if rain_pct >= 15 else "tørt" if rain_pct <= -15 else "normalt"
    names = {
        ("varmt", "vådt"): ("Et lunt og vådt år", "🌦️"), ("varmt", "tørt"): ("Et varmt og tørt år", "☀️"),
        ("koldt", "vådt"): ("Et koldt og vådt år", "🌧️"), ("koldt", "tørt"): ("Et koldt og tørt år", "❄️"),
        ("varmt", "normalt"): ("Et varmt år", "🌡️"), ("koldt", "normalt"): ("Et koldt år", "🧣"),
        ("normalt", "vådt"): ("Et vådt år", "☔"), ("normalt", "tørt"): ("Et tørt år", "🌵"),
        ("normalt", "normalt"): ("Et helt almindeligt år", "⛅"),
    }
    title, icon = names.get((t or "normalt", r or "normalt"))
    return {"title": title, "icon": icon, "temp": t, "rain": r}


def wrapped(s: Settings, year: int) -> dict:
    d = stats.data(s)
    start, end = date(year, 1, 1), min(date(year, 12, 31), date.today())
    days = d.between(start, end)
    p = stats.period(days, s)
    prev_days = d.between(date(year - 1, 1, 1), date(year - 1, 12, 31))
    # only a complete year is a fair comparison; a year that starts in May has few frost days
    prev = stats.period(prev_days, s) if len(prev_days) >= 365 and prev_days[0]["d"].month == 1 else None
    complete = end == date(year, 12, 31) and days and days[0]["d"] == start

    # compare with your own average when the year is complete and there is more than one year to average
    ref = normal(s) if complete and stats.years(s)["normal"]["years"] > 1 else {"temp": None, "rain": None, "years": 0}
    temp_dev = round(p["mean"] - ref["temp"], 1) if p["mean"] is not None and ref["temp"] is not None else None
    rain_pct = round((p["rain"] - ref["rain"]) / ref["rain"] * 100) if p["rain"] is not None and ref["rain"] else None

    months = [m for m in stats.months(s) if m["year"] == year]
    full_t = [m for m in months if m["temp_days"] >= 25]
    full_r = [m for m in months if m["rain_days_known"] >= 25]

    def pick(rows, key, fn):
        if not rows:
            return None
        m = fn(rows, key=lambda r: r[key])
        return {"name": m["name"], "value": m[key]}

    spring = [x for x in days if x["d"].month < 7 and x["tmin"] is not None and x["tmin"] < 0]
    autumn = [x for x in days if x["d"].month >= 7 and x["tmin"] is not None and x["tmin"] < 0]
    dry = stats.streak(days, lambda x: x["rain"] is not None and x["rain"] < s.rain_day_mm)
    wet = stats.streak(days, lambda x: x["rain"] is not None and x["rain"] >= s.rain_day_mm)

    hours = [h for h in d.temp_hours if stats.in_range(h[0], start, end)]
    rain_hours = [h for h in d.rain_hours if stats.in_range(h[0], start, end)]
    hottest = max(hours, key=lambda h: h[3], default=None)
    wettest_hour = max(rain_hours, key=lambda h: h[1], default=None)

    def fmt_hour(ts):
        return stats.local_dt(ts).strftime("%Y-%m-%dT%H:00")

    return {
        "year": year,
        "complete": bool(complete),
        "days": len(days),
        **p,
        "previous": {k: prev[k] if prev else None
                     for k in ("mean", "rain", "rain_days", "frost_days", "summer_days", "degree_days")},
        "normal": ref,
        "temp_dev": temp_dev,
        "rain_pct": rain_pct,
        "persona": persona(temp_dev, rain_pct),
        "months": {
            "warmest": pick(full_t, "mean", max), "coldest": pick(full_t, "mean", min),
            "wettest": pick(full_r, "rain", max), "driest": pick(full_r, "rain", min),
        },
        "frost": {
            "last_spring": spring[-1]["date"] if spring else None,
            "first_autumn": autumn[0]["date"] if autumn else None,
        },
        "dry_spell": dry if dry["length"] else None,
        "wet_spell": wet if wet["length"] > 1 else None,
        "facts": {
            "hours_above_20": sum(1 for h in hours if h[1] >= 20),
            "hours_below_0": sum(1 for h in hours if h[1] < 0),
            "rain_hours": sum(1 for h in rain_hours if h[1] >= 0.1),
            "hottest_hour": {"value": stats.r1(hottest[3]), "at": fmt_hour(hottest[0])} if hottest else None,
            "wettest_hour": {"value": stats.r1(wettest_hour[1]), "at": fmt_hour(wettest_hour[0])}
            if wettest_hour and wettest_hour[1] > 0 else None,
        },
        "extras": [{k: c.get(k) for k in ("name", "unit", "type", "mean", "max", "max_date", "min", "min_date", "total")}
                   for c in extras.cards(s, start, end, "month")],
        "stripes": [[x["date"], stats.r1(x["tmean"])] for x in days],
    }
