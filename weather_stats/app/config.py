"""Settings come from Home Assistant's /data/options.json, with env vars as fallback for local dev."""
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
# The add-on's public config folder (map: addon_config), visible as addon_configs/<slug> over Samba.
# Falls back to DATA_DIR when it isn't mounted, e.g. in local development.
DB_DIR = Path(os.environ.get("DB_DIR") or ("/config" if os.path.isdir("/config") else DATA_DIR))


@dataclass
class Settings:
    temperature_entity: str = "sensor.ude_ude_temperatur"
    rain_entity: str = "sensor.regn_idag_stampe"
    rain_day_mm: float = 1.0      # a day with at least this much rain counts as a rain day (DMI uses 1 mm)
    heating_base: float = 17.0    # degree days are counted below this daily mean (Danish standard: 17 °C)
    extra_sensors: List[str] = field(default_factory=list)  # more sensors: humidity, wind, pressure, ...
    publish_sensors: bool = True  # create sensor.weather_stats_* in Home Assistant
    fire_events: bool = True      # fire weather_stats_record events on new records
    ha_url: str = ""              # http(s) base of Home Assistant's API
    ha_token: str = ""

    @property
    def collector_enabled(self) -> bool:
        return bool(self.ha_url and self.ha_token and (self.temperature_entity or self.rain_entity))

    @property
    def ws_url(self) -> str:
        base = self.ha_url.rstrip("/")
        ws = "ws" + base[4:] if base.startswith("http") else base
        # the Supervisor proxies Core's API at /core/api and its websocket at /core/websocket
        return ws + ("/websocket" if base.endswith("/core") else "/api/websocket")

    @property
    def api_url(self) -> str:
        return self.ha_url.rstrip("/") + "/api"

    @property
    def entities(self) -> dict:
        return {k: v for k, v in (("temperature", self.temperature_entity), ("rain", self.rain_entity)) if v}

    @property
    def extras(self) -> List[str]:
        main = set(self.entities.values())
        return [e for e in dict.fromkeys(self.extra_sensors) if e not in main]

    @property
    def all_entities(self) -> List[str]:
        return list(self.entities.values()) + self.extras


def parse_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() not in ("0", "false", "no", "nej", "off", "")


def parse_list(value) -> List[str]:
    items = value if isinstance(value, list) else str(value or "").split(",")
    return [str(v).strip() for v in items if str(v).strip()]


def load_settings() -> Settings:
    options = {}
    options_file = DATA_DIR / "options.json"
    if options_file.exists():
        options = json.loads(options_file.read_text(encoding="utf-8"))

    def pick(key, default):
        value = options.get(key)
        if value in (None, ""):
            value = os.environ.get(key.upper())
        return default if value in (None, "") else value

    supervisor_token = os.environ.get("SUPERVISOR_TOKEN", "")
    return Settings(
        temperature_entity=str(pick("temperature_entity", Settings.temperature_entity)).strip(),
        rain_entity=str(pick("rain_entity", Settings.rain_entity)).strip(),
        rain_day_mm=float(pick("rain_day_mm", 1.0)),
        heating_base=float(pick("heating_base", 17.0)),
        extra_sensors=parse_list(pick("extra_sensors", [])),
        publish_sensors=parse_bool(pick("publish_sensors", True)),
        fire_events=parse_bool(pick("fire_events", True)),
        ha_url=("http://supervisor/core" if supervisor_token else os.environ.get("HA_URL", "")).rstrip("/"),
        ha_token=supervisor_token or os.environ.get("HA_TOKEN", ""),
    )
