"""Weather statistics built from the hourly rows.

Everything is grouped by local date (the add-on runs in Home Assistant's time zone). Rain is counted from
how much the rain sensor rises: a drop means it was reset (a "rain today" sensor at midnight), so both
daily sensors and ever-growing counters work.
"""
import csv
import io
import threading
from datetime import date, datetime, timedelta
from typing import Callable, Dict, List, Optional

import db
from config import Settings

RESET_TOLERANCE = 0.05  # mm; smaller drops are sensor noise, not a reset
MONTHS = ["januar", "februar", "marts", "april", "maj", "juni", "juli", "august", "september", "oktober",
          "november", "december"]

_lock = threading.Lock()
_cache: dict = {"key": None, "data": None}


def local_dt(ts: float) -> datetime:
    return datetime.fromtimestamp(ts)


def r1(v: Optional[float]) -> Optional[float]:
    return None if v is None else round(v, 1)


def avg(values) -> Optional[float]:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def load_hours(entity: str) -> list:
    """(hour, mean, min, max) for one sensor; a missing mean/min/max is filled from the others."""
    out = []
    for r in db.query("SELECT hour, mean, min, max FROM hourly WHERE entity=? ORDER BY hour", (entity,)):
        lo = r["min"] if r["min"] is not None else r["mean"]
        hi = r["max"] if r["max"] is not None else r["mean"]
        mean = r["mean"] if r["mean"] is not None else avg([lo, hi])
        if mean is not None:
            out.append((r["hour"], mean, lo, hi))
    return out


class Data:
    """All days and hours, computed once per database change."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.temp_hours = []  # (hour, mean, min, max)
        self.rain_hours = []  # (hour, mm that hour)
        days: Dict[date, dict] = {}

        def day(d: date) -> dict:
            return days.setdefault(d, {"tmin": None, "tmax": None, "means": [], "rain": None})

        if settings.temperature_entity:
            for hour, mean, lo, hi in load_hours(settings.temperature_entity):
                self.temp_hours.append((hour, mean, lo, hi))
                d = day(local_dt(hour).date())
                d["tmin"] = lo if d["tmin"] is None else min(d["tmin"], lo)
                d["tmax"] = hi if d["tmax"] is None else max(d["tmax"], hi)
                d["means"].append(mean)

        rain_dates = []
        if settings.rain_entity:
            rows = db.query("SELECT hour, mean, max FROM hourly WHERE entity=? ORDER BY hour", (settings.rain_entity,))
            for hour, mm in rain_increments([(r["hour"], r["max"] if r["max"] is not None else r["mean"]) for r in rows]):
                self.rain_hours.append((hour, mm))
                d = day(local_dt(hour).date())
                d["rain"] = (d["rain"] or 0) + mm
                rain_dates.append(local_dt(hour).date())

        self.days: List[dict] = []
        if days:
            first, last = min(days), max(days)
            rain_span = (min(rain_dates), max(rain_dates)) if rain_dates else None
            d = first
            while d <= last:
                raw = days.get(d) or {"tmin": None, "tmax": None, "means": [], "rain": None}
                rain = raw["rain"]
                if rain is None and rain_span and rain_span[0] <= d <= rain_span[1]:
                    rain = 0.0  # the sensor was there and didn't rise
                self.days.append({
                    "date": d.isoformat(), "d": d,
                    "tmin": raw["tmin"], "tmax": raw["tmax"], "tmean": avg(raw["means"]),
                    "rain": rain, "hours": len(raw["means"]),
                })
                d += timedelta(days=1)
        self.index = {x["d"]: i for i, x in enumerate(self.days)}
        self.extra_hours = {e: load_hours(e) for e in settings.extras}

    @property
    def first(self) -> Optional[date]:
        return self.days[0]["d"] if self.days else None

    def between(self, start: date, end: date) -> List[dict]:
        if not self.days:
            return []
        # the days are continuous from the first to the last, so the position is the distance from the first
        lo = max(0, (start - self.first).days)
        hi = min(len(self.days) - 1, (end - self.first).days)
        return self.days[lo:hi + 1] if lo <= hi else []


def rain_increments(rows) -> list:
    """(hour, sensor value) -> (hour, mm fallen that hour). The first value is the baseline."""
    out, prev = [], None
    for hour, value in rows:
        if value is None:
            continue
        if prev is None:
            inc = 0.0
        elif value < prev - RESET_TOLERANCE:
            inc = value  # reset: everything since then is new rain
        else:
            inc = max(0.0, value - prev)
        out.append((hour, inc))
        prev = value
    return out


def data(settings: Settings) -> Data:
    key = (db.version, settings.temperature_entity, settings.rain_entity, tuple(settings.extras), date.today())
    with _lock:
        if _cache["key"] != key:
            _cache["data"], _cache["key"] = Data(settings), key
        return _cache["data"]


# --- periods ---------------------------------------------------------------------------------------

def period(days: List[dict], s: Settings) -> dict:
    temp = [d for d in days if d["tmean"] is not None]
    rain = [d for d in days if d["rain"] is not None]
    warm = max(temp, key=lambda d: d["tmax"], default=None)
    cold = min(temp, key=lambda d: d["tmin"], default=None)
    wet = max(rain, key=lambda d: d["rain"], default=None)
    return {
        "days": len(days),
        "temp_days": len(temp),
        "rain_days_known": len(rain),
        "mean": r1(avg(d["tmean"] for d in temp)),
        "max": r1(warm["tmax"]) if warm else None, "max_date": warm["date"] if warm else None,
        "min": r1(cold["tmin"]) if cold else None, "min_date": cold["date"] if cold else None,
        "rain": r1(sum(d["rain"] for d in rain)) if rain else None,
        "wettest": r1(wet["rain"]) if wet else None, "wettest_date": wet["date"] if wet else None,
        "rain_days": sum(1 for d in rain if d["rain"] >= s.rain_day_mm),
        "dry_days": sum(1 for d in rain if d["rain"] < s.rain_day_mm),
        "frost_days": sum(1 for d in temp if d["tmin"] < 0),
        "ice_days": sum(1 for d in temp if d["tmax"] < 0),
        "summer_days": sum(1 for d in temp if d["tmax"] > 25),
        "heat_days": sum(1 for d in temp if d["tmax"] > 30),
        "tropical_nights": sum(1 for d in temp if d["tmin"] > 20),
        "degree_days": round(sum(max(0.0, s.heating_base - d["tmean"]) for d in temp)),
    }


def shift_year(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 February
        return d.replace(year=d.year + years, day=28)


def summary(s: Settings, start: date, end: date) -> dict:
    data_ = data(s)
    length = (end - start).days + 1
    prev_end = start - timedelta(days=1)
    cur = period(data_.between(start, end), s)
    prev = period(data_.between(prev_end - timedelta(days=length - 1), prev_end), s)
    last_year = period(data_.between(shift_year(start, -1), shift_year(end, -1)), s)
    return {"start": start.isoformat(), "end": end.isoformat(), **cur, "previous": prev, "last_year": last_year}


# --- charts ------------------------------------------------------------------------------------------

def bucket_key(d: date, bucket: str) -> date:
    if bucket == "week":
        return d - timedelta(days=d.weekday())
    if bucket == "month":
        return d.replace(day=1)
    return d


def timeline(s: Settings, start: date, end: date, bucket: str) -> dict:
    groups: Dict[date, list] = {}
    for d in data(s).between(start, end):
        groups.setdefault(bucket_key(d["d"], bucket), []).append(d)
    out = {"labels": [], "tmin": [], "tmax": [], "tmean": [], "rain": [], "rain_days": []}
    for key in sorted(groups):
        ds = groups[key]
        temp = [d for d in ds if d["tmean"] is not None]
        rain = [d["rain"] for d in ds if d["rain"] is not None]
        out["labels"].append(key.isoformat())
        out["tmin"].append(r1(min((d["tmin"] for d in temp), default=None)))
        out["tmax"].append(r1(max((d["tmax"] for d in temp), default=None)))
        out["tmean"].append(r1(avg(d["tmean"] for d in temp)))
        out["rain"].append(r1(sum(rain)) if rain else None)
        out["rain_days"].append(sum(1 for v in rain if v >= s.rain_day_mm))
    return out


def in_range(hour: int, start: date, end: date) -> bool:
    return start <= local_dt(hour).date() <= end


def hours(s: Settings, start: date, end: date) -> dict:
    """The day's rhythm: mean temperature per hour of the day, and when the rain falls."""
    d = data(s)
    temps: List[list] = [[] for _ in range(24)]
    for hour, mean, _, _ in d.temp_hours:
        if in_range(hour, start, end):
            temps[local_dt(hour).hour].append(mean)
    rain = [0.0] * 24
    for hour, mm in d.rain_hours:
        if in_range(hour, start, end):
            rain[local_dt(hour).hour] += mm
    total = sum(rain)
    return {
        "temp": [r1(avg(t)) for t in temps],
        "rain_share": [round(100 * v / total, 1) if total else 0 for v in rain],
        "rain": [r1(v) for v in rain],
    }


def calendar(s: Settings, year: int) -> dict:
    days = data(s).between(date(year, 1, 1), date(year, 12, 31))
    years = sorted({d["d"].year for d in data(s).days}, reverse=True)
    return {"year": year, "years": years,
            "days": [[d["date"], r1(d["tmean"]), r1(d["rain"])] for d in days]}


# --- records & streaks -------------------------------------------------------------------------------

def streak(days: List[dict], pred: Callable[[dict], Optional[bool]]) -> dict:
    """The longest run of days where pred is true, and the run going on at the end. Unknown days break it."""
    best = {"length": 0, "start": None, "end": None}
    run_start, length = None, 0
    for d in days:
        if pred(d):
            run_start = d["date"] if length == 0 else run_start
            length += 1
            if length > best["length"]:
                best = {"length": length, "start": run_start, "end": d["date"]}
        else:
            length = 0
    return {**best, "current": length}


def records(s: Settings, start: date, end: date) -> list:
    days = data(s).between(start, end)
    temp = [d for d in days if d["tmean"] is not None]
    rain = [d for d in days if d["rain"] is not None]
    out = []

    def add(key, label, value, unit, day=None, until=None):
        if value is not None:
            out.append({"key": key, "label": label, "value": value, "unit": unit, "date": day, "until": until})

    if temp:
        hot = max(temp, key=lambda d: d["tmax"])
        cold = min(temp, key=lambda d: d["tmin"])
        warm_day = max(temp, key=lambda d: d["tmean"])
        cold_day = min(temp, key=lambda d: d["tmean"])
        swing = max(temp, key=lambda d: d["tmax"] - d["tmin"])
        add("hot", "Højeste temperatur", r1(hot["tmax"]), "°", hot["date"])
        add("cold", "Laveste temperatur", r1(cold["tmin"]), "°", cold["date"])
        add("warm_day", "Varmeste døgn (middel)", r1(warm_day["tmean"]), "°", warm_day["date"])
        add("cold_day", "Koldeste døgn (middel)", r1(cold_day["tmean"]), "°", cold_day["date"])
        add("swing", "Største udsving på et døgn", r1(swing["tmax"] - swing["tmin"]), "°", swing["date"])
    if rain:
        wet = max(rain, key=lambda d: d["rain"])
        if wet["rain"] > 0:
            add("wet", "Vådeste dag", r1(wet["rain"]), "mm", wet["date"])
        dry = streak(days, lambda d: d["rain"] is not None and d["rain"] < s.rain_day_mm)
        if dry["length"]:
            add("dry", "Længste tørre periode", dry["length"], "dage", dry["start"], dry["end"])
        wet_run = streak(days, lambda d: d["rain"] is not None and d["rain"] >= s.rain_day_mm)
        if wet_run["length"] > 1:
            add("wet_run", "Flest regnvejrsdage i træk", wet_run["length"], "dage", wet_run["start"], wet_run["end"])
    if temp:
        frost = streak(days, lambda d: d["tmin"] is not None and d["tmin"] < 0)
        if frost["length"] > 1:
            add("frost_run", "Flest frostnætter i træk", frost["length"], "dage", frost["start"], frost["end"])
        summer = streak(days, lambda d: d["tmax"] is not None and d["tmax"] > 25)
        if summer["length"] > 1:
            add("summer_run", "Flest sommerdage i træk", summer["length"], "dage", summer["start"], summer["end"])
    return out


# --- insights ----------------------------------------------------------------------------------------

def fmt_num(v: float, decimals: int = 1) -> str:
    return f"{v:.{decimals}f}".replace(".", ",")


def fmt_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day}. {MONTHS[d.month - 1]}" + ("" if d.year == date.today().year else f" {d.year}")


def insights(s: Settings, start: date, end: date) -> list:
    d = data(s)
    out = []
    cur = summary(s, start, end)
    ly = cur["last_year"]
    enough = lambda p: p["temp_days"] >= 0.7 * cur["days"]  # noqa: E731

    if cur["mean"] is not None and ly["mean"] is not None and enough(ly) and enough(cur):
        diff = cur["mean"] - ly["mean"]
        if abs(diff) >= 0.1:
            out.append({"icon": "thermo", "text": f"{fmt_num(abs(diff))}° {'varmere' if diff > 0 else 'koldere'} "
                                                  f"end samme periode sidste år ({fmt_num(ly['mean'])}°)."})
    if cur["rain"] is not None and ly["rain"] is not None and ly["rain_days_known"] >= 0.7 * cur["days"]:
        diff = cur["rain"] - ly["rain"]
        if abs(diff) >= 1:
            out.append({"icon": "rain", "text": f"{fmt_num(abs(diff), 0)} mm {'mere' if diff > 0 else 'mindre'} regn "
                                                f"end samme periode sidste år ({fmt_num(ly['rain'], 0)} mm)."})

    known_rain = [x for x in d.days if x["rain"] is not None]
    if known_rain:
        dry = streak(known_rain, lambda x: x["rain"] < s.rain_day_mm)["current"]
        last_wet = next((x for x in reversed(known_rain) if x["rain"] >= s.rain_day_mm), None)
        if dry >= 3:
            since = f" Sidst var {fmt_date(last_wet['date'])}." if last_wet else ""
            out.append({"icon": "sun", "text": f"Det har ikke regnet mindst {fmt_num(s.rain_day_mm)} mm "
                                               f"på en dag i {dry} dage.{since}"})
        wet = streak(known_rain, lambda x: x["rain"] >= s.rain_day_mm)["current"]
        if wet >= 3:
            out.append({"icon": "rain", "text": f"{wet} regnvejrsdage i træk."})

    today = date.today()
    season_start = date(today.year if today.month >= 7 else today.year - 1, 7, 1)
    season = [x for x in d.between(season_start, today) if x["tmin"] is not None]
    if season and season_start >= (d.first or today):
        first_frost = next((x for x in season if x["tmin"] < 0), None)
        if first_frost:
            out.append({"icon": "frost", "text": f"Sæsonens første frostnat var {fmt_date(first_frost['date'])} "
                                                 f"({fmt_num(first_frost['tmin'])}°)."})
        elif today.month in (9, 10, 11, 12):
            out.append({"icon": "frost", "text": "Ingen frost endnu denne vinter."})

    this_year = [x for x in d.between(date(today.year, 1, 1), today) if x["tmax"] is not None]
    if this_year:
        hot = max(this_year, key=lambda x: x["tmax"])
        out.append({"icon": "hot", "text": f"Årets varmeste dag indtil videre: {fmt_date(hot['date'])} "
                                           f"med {fmt_num(hot['tmax'])}°."})

    out.extend(month_rank(s, today))
    if cur["tropical_nights"]:
        out.append({"icon": "moon", "text": f"{cur['tropical_nights']} tropenætter (over 20° hele natten) i perioden."})
    if cur["degree_days"] and ly["degree_days"] and enough(ly) and enough(cur):
        pct = (cur["degree_days"] - ly["degree_days"]) / ly["degree_days"] * 100
        if abs(pct) >= 3:
            out.append({"icon": "house", "text": f"{cur['degree_days']} graddage: {fmt_num(abs(pct), 0)} % "
                                                 f"{'mere' if pct > 0 else 'mindre'} opvarmningsbehov end sidste år."})
    return out


def month_rank(s: Settings, today: date) -> list:
    """How the month so far ranks against the same month in other years (same days of the month)."""
    d = data(s)
    rows = []
    for year in sorted({x["d"].year for x in d.days}):
        start = date(year, today.month, 1)
        end = start.replace(day=min(today.day, 28 if today.month == 2 else today.day))
        days = [x for x in d.between(start, end) if x["tmean"] is not None]
        if len(days) >= 0.8 * ((end - start).days + 1):
            rows.append((year, avg(x["tmean"] for x in days)))
    if len(rows) < 2 or rows[-1][0] != today.year:
        return []
    mine = rows[-1][1]
    rank = 1 + sum(1 for _, v in rows if v > mine)
    month = MONTHS[today.month - 1]
    if rank == 1:
        text = f"Den varmeste {month} i målingerne indtil videre ({len(rows)} år)."
    elif rank == len(rows):
        text = f"Den koldeste {month} i målingerne indtil videre ({len(rows)} år)."
    else:
        text = f"Nummer {rank} af {len(rows)} på listen over varmeste {month} indtil videre."
    return [{"icon": "calendar", "text": text}]


# --- months & years ----------------------------------------------------------------------------------

def months(s: Settings) -> list:
    groups: Dict[tuple, list] = {}
    for d in data(s).days:
        groups.setdefault((d["d"].year, d["d"].month), []).append(d)
    out = []
    for (year, month), ds in sorted(groups.items(), reverse=True):
        p = period(ds, s)
        out.append({"year": year, "month": month, "name": MONTHS[month - 1], **p})
    return out


def years(s: Settings) -> dict:
    d = data(s)
    by_year: Dict[int, list] = {}
    for x in d.days:
        by_year.setdefault(x["d"].year, []).append(x)
    out = []
    month_means: List[list] = [[] for _ in range(12)]
    month_rain: List[list] = [[] for _ in range(12)]
    for year in sorted(by_year):
        temp, rain = [None] * 12, [None] * 12
        for m in range(12):
            ds = [x for x in by_year[year] if x["d"].month == m + 1]
            t = [x["tmean"] for x in ds if x["tmean"] is not None]
            rr = [x["rain"] for x in ds if x["rain"] is not None]
            temp[m] = r1(avg(t))
            rain[m] = r1(sum(rr)) if rr else None
            full = len(ds) >= 28 and (date(year, m + 1, 1) < date.today().replace(day=1))
            if full and len(t) >= 25:
                month_means[m].append(avg(t))
            if full and len(rr) >= 25:
                month_rain[m].append(sum(rr))
        out.append({**period(by_year[year], s), "year": year, "month_temp": temp, "month_rain": rain})
    return {
        "years": out,
        "months": MONTHS,
        # the average of the complete months measured, so a year can be compared with "normal" for this place
        "normal": {"temp": [r1(avg(v)) for v in month_means],
                   "rain": [r1(avg(v)) for v in month_rain],
                   "years": len({y["year"] for y in out})},
    }


# --- one day -----------------------------------------------------------------------------------------

def day(s: Settings, when: date) -> Optional[dict]:
    d = data(s)
    i = d.index.get(when)
    if i is None:
        return None
    temp = {local_dt(h).hour: (r1(mean), r1(lo), r1(hi)) for h, mean, lo, hi in d.temp_hours
            if local_dt(h).date() == when}
    rain = [0.0] * 24
    for h, mm in d.rain_hours:
        if local_dt(h).date() == when:
            rain[local_dt(h).hour] += mm
    start = datetime.combine(when, datetime.min.time()).timestamp()
    samples = []
    if s.temperature_entity:
        samples = [[r["ts"] * 1000, r1(r["value"])] for r in db.query(
            "SELECT ts, value FROM samples WHERE entity=? AND ts>=? AND ts<? ORDER BY ts",
            (s.temperature_entity, start, start + 86400 + 3600))
            if local_dt(r["ts"]).date() == when]
    x = d.days[i]
    return {
        "date": x["date"],
        "summary": {k: (r1(x[k]) if isinstance(x[k], float) else x[k]) for k in ("tmin", "tmax", "tmean", "rain")},
        "prev": d.days[i - 1]["date"] if i > 0 else None,
        "next": d.days[i + 1]["date"] if i + 1 < len(d.days) else None,
        "temp_mean": [temp.get(h, (None,))[0] for h in range(24)],
        "temp_min": [temp.get(h, (None, None))[1] for h in range(24)],
        "temp_max": [temp.get(h, (None, None, None))[2] for h in range(24)],
        "rain": [r1(v) for v in rain],
        "samples": samples,
        "same_day": same_day(s, when),
    }


def same_day(s: Settings, when: date) -> list:
    """The same date in earlier years."""
    out = []
    d = data(s)
    for years_back in range(1, 30):
        other = shift_year(when, -years_back)
        if d.first is None or other < d.first:
            break
        i = d.index.get(other)
        if i is not None and d.days[i]["tmean"] is not None:
            x = d.days[i]
            out.append({"date": x["date"], "tmin": r1(x["tmin"]), "tmax": r1(x["tmax"]),
                        "tmean": r1(x["tmean"]), "rain": r1(x["rain"])})
    return out


# --- now ----------------------------------------------------------------------------------------------

def latest_value(entity: str, before: Optional[float] = None) -> Optional[dict]:
    sql = "SELECT ts, value FROM samples WHERE entity=?" + (" AND ts<=?" if before else "") + " ORDER BY ts DESC LIMIT 1"
    rows = db.query(sql, (entity, before) if before else (entity,))
    return rows[0] if rows else None


def now(s: Settings, current: Dict[str, dict], now_ts: float) -> dict:
    out = {}
    for kind, entity in s.entities.items():
        cur = dict(current.get(entity) or {})
        if cur.get("value") is None:  # no live value (yet): fall back to the newest stored reading
            last = latest_value(entity)
            if last:
                cur.update(value=last["value"], ts=last["ts"])
        cur.setdefault("unit", db.get_meta(f"unit:{entity}", "°C" if kind == "temperature" else "mm"))
        cur.setdefault("name", db.get_meta(f"name:{entity}", entity))
        cur["entity"] = entity
        if kind == "temperature" and cur.get("value") is not None:
            hour_ago = latest_value(entity, now_ts - 3600)
            cur["trend"] = r1(cur["value"] - hour_ago["value"]) if hour_ago else None
        if cur.get("value") is not None:
            cur["value"] = r1(cur["value"])
        out[kind] = cur
    d = data(s)
    i = d.index.get(date.today())
    if i is not None:
        x = d.days[i]
        out["today"] = {"tmin": r1(x["tmin"]), "tmax": r1(x["tmax"]), "rain": r1(x["rain"])}
    return out


# --- export -------------------------------------------------------------------------------------------

def export_csv(s: Settings, start: date, end: date) -> str:
    """Semicolons and decimal commas, with a BOM, so it opens straight in Danish Excel."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(["dato", "middel °C", "min °C", "maks °C", "nedbør mm"])
    num = lambda v: "" if v is None else fmt_num(v)  # noqa: E731
    for d in data(s).between(start, end):
        w.writerow([d["date"], num(d["tmean"]), num(d["tmin"]), num(d["tmax"]), num(d["rain"])])
    return "﻿" + buf.getvalue()
