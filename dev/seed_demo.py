"""Fill a database with made-up but plausible Danish weather, for local development and the tests.

    .venv/Scripts/python dev/seed_demo.py

Two and a half years of hourly statistics (as if they came from Home Assistant's recorder), plus raw
readings for the last three days.
"""
import math
import os
import random
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("DATA_DIR", str(ROOT / "dev" / "data"))
os.environ.setdefault("DB_DIR", os.environ["DATA_DIR"])
sys.path.insert(0, str(ROOT / "weather_stats" / "app"))

import db  # noqa: E402
from config import DB_DIR, Settings  # noqa: E402

TEMP, RAIN = Settings.temperature_entity, Settings.rain_entity


def main() -> None:
    path = DB_DIR / db.DB_NAME
    for suffix in ("", "-wal", "-shm"):
        p = path.with_name(db.DB_NAME + suffix)
        if p.exists():
            p.unlink()
    rnd = random.Random(42)
    now = int(time.time()) // 3600 * 3600
    start = now - int(2.5 * 365 * 86400)
    temp_rows, rain_rows = [], []
    weather, rain_today, wet_spell = 0.0, 0.0, 0
    raw_from = now - 3 * 86400
    temp_samples, rain_samples = [], []
    for hour in range(start, now + 3600, 3600):
        dt = datetime.fromtimestamp(hour)
        doy = dt.timetuple().tm_yday
        season = 8.5 - 8.2 * math.cos(2 * math.pi * (doy - 20) / 365)
        daily = (2 + 2.5 * math.sin(2 * math.pi * (doy - 80) / 365)) * math.sin(2 * math.pi * (dt.hour - 9) / 24)
        weather = weather * 0.97 + rnd.gauss(0, 0.6)
        mean = season + daily + weather
        if dt.hour == 0:
            rain_today = 0.0
        if wet_spell > 0 or rnd.random() < 0.025:
            wet_spell = wet_spell - 1 if wet_spell > 0 else rnd.randint(2, 10)
            if rnd.random() < 0.6:
                rain_today += round(rnd.expovariate(1 / 1.1), 1)
        if hour < raw_from:
            temp_rows.append((hour, round(mean, 2), round(mean - rnd.uniform(0.1, 0.6), 2),
                              round(mean + rnd.uniform(0.1, 0.6), 2)))
            rain_rows.append((hour, rain_today, rain_today, rain_today))
        else:
            for minute in range(0, 60, 10):
                temp_samples.append((hour + minute * 60, round(mean + rnd.gauss(0, 0.15), 1)))
            rain_samples.append((hour + 1800, rain_today))
    db.add_hourly(TEMP, temp_rows)
    db.add_hourly(RAIN, rain_rows)
    db.add_samples(TEMP, temp_samples)
    db.add_samples(RAIN, rain_samples)
    db.set_meta(f"unit:{TEMP}", "°C")
    db.set_meta(f"name:{TEMP}", "Ude temperatur")
    db.set_meta(f"unit:{RAIN}", "mm")
    db.set_meta(f"name:{RAIN}", "Regn i dag")
    print(f"demo data written to {path}: {len(temp_rows)} hours, {len(temp_samples)} readings")


if __name__ == "__main__":
    main()
