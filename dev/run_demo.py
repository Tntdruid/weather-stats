"""Run the page locally against dev/data (fill it first with dev/seed_demo.py).

    .venv/Scripts/python dev/run_demo.py

Set HA_URL (e.g. http://homeassistant.local:8123) and HA_TOKEN (a long-lived access token) to collect
from a real Home Assistant as well.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "weather_stats" / "app"
os.environ.setdefault("DATA_DIR", str(ROOT / "dev" / "data"))
os.environ.setdefault("EXTRA_SENSORS", "sensor.demo_fugtighed,sensor.demo_lufttryk,sensor.demo_vind,sensor.demo_lys")
os.chdir(APP)
sys.path.insert(0, str(APP))

import uvicorn  # noqa: E402

uvicorn.run("main:app", host="127.0.0.1", port=int(os.environ.get("PORT", 8099)))
