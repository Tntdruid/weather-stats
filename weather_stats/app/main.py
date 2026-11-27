import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Optional, Tuple

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import db
import extras
import publisher
import stats
import wrapped as wrapped_
from collector import Collector
from publisher import Publisher
from config import load_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("main")

settings = load_settings()
STATIC = Path(__file__).parent / "static"
state = {"collector": None, "publisher": None}


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.connect()
    tasks = []
    if settings.collector_enabled:
        collector = Collector(settings)
        state["collector"] = collector
        tasks.append(asyncio.create_task(collector.run()))
        if settings.publish_sensors or settings.fire_events:
            pub = Publisher(settings)
            state["publisher"] = pub
            tasks.append(asyncio.create_task(pub.run()))
    else:
        log.warning("no Home Assistant connection (homeassistant_api / HA_URL+HA_TOKEN) - serving stored data only")
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(lifespan=lifespan)


def parse_date(value: Optional[str], default: date) -> date:
    if not value:
        return default
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, f"ugyldig dato: {value}")


def span(start: Optional[str], end: Optional[str]) -> Tuple[date, date]:
    first = stats.data(settings).first or date.today()
    lo, hi = parse_date(start, first), parse_date(end, date.today())
    if lo > hi:
        raise HTTPException(422, "start ligger efter slut")
    return lo, hi


@app.get("/api/meta")
def meta():
    c = state["collector"]
    d = stats.data(settings)
    return {
        "entities": settings.entities,
        "names": {k: db.get_meta(f"name:{e}", e) for k, e in settings.entities.items()},
        "first_day": d.first.isoformat() if d.first else None,
        "last_day": d.days[-1]["date"] if d.days else None,
        "extras": settings.extras,
        "rain_day_mm": settings.rain_day_mm,
        "heating_base": settings.heating_base,
        "collector": {
            "enabled": settings.collector_enabled,
            "connected": c.state.connected if c else False,
            "syncing": c.state.syncing if c else False,
            "last_update": c.state.last_update if c else None,
            "last_error": c.state.last_error if c else None,
        },
        "publisher": {
            "sensors": settings.publish_sensors,
            "events": settings.fire_events,
            "last_publish": state["publisher"].last_publish if state["publisher"] else None,
            "last_error": state["publisher"].last_error if state["publisher"] else None,
        },
    }


@app.get("/api/now")
def now():
    c = state["collector"]
    return stats.now(settings, c.state.current if c else {}, time.time())


@app.get("/api/latest")
def latest():
    """Cheap change marker; the page polls it and reloads its data when it moves."""
    return {"marker": db.version}


@app.get("/api/summary")
def summary(start: Optional[str] = None, end: Optional[str] = None):
    return stats.summary(settings, *span(start, end))


@app.get("/api/timeline")
def timeline(start: Optional[str] = None, end: Optional[str] = None,
             bucket: str = Query("day", pattern="^(day|week|month)$")):
    return stats.timeline(settings, *span(start, end), bucket)


@app.get("/api/hours")
def hours(start: Optional[str] = None, end: Optional[str] = None):
    return stats.hours(settings, *span(start, end))


@app.get("/api/records")
def records(start: Optional[str] = None, end: Optional[str] = None):
    return stats.records(settings, *span(start, end))


@app.get("/api/insights")
def insights(start: Optional[str] = None, end: Optional[str] = None):
    return stats.insights(settings, *span(start, end))


@app.get("/api/extras")
def extra_sensors(start: Optional[str] = None, end: Optional[str] = None,
                  bucket: str = Query("day", pattern="^(day|week|month)$")):
    return extras.cards(settings, *span(start, end), bucket)


@app.get("/api/sensors")
def ha_sensors():
    """What is sent to Home Assistant as sensor.weather_stats_*."""
    return publisher.sensors(settings, time.time())


@app.get("/api/wrapped")
def wrapped(year: Optional[int] = None):
    years = wrapped_.years_available(settings)
    year = year or (years[0] if years else date.today().year)
    return {"years": years, **wrapped_.wrapped(settings, year)}


@app.get("/api/calendar")
def calendar(year: Optional[int] = None):
    return stats.calendar(settings, year or date.today().year)


@app.get("/api/months")
def months():
    return stats.months(settings)


@app.get("/api/years")
def years():
    return stats.years(settings)


@app.get("/api/day")
def day(date_: str = Query(alias="date")):
    data = stats.day(settings, parse_date(date_, date.today()))
    if not data:
        raise HTTPException(404, "Ingen målinger den dag")
    return data


@app.get("/api/export.csv")
def export(start: Optional[str] = None, end: Optional[str] = None):
    lo, hi = span(start, end)
    return Response(stats.export_csv(settings, lo, hi), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="vejrstatistik-{lo}-{hi}.csv"'})


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
