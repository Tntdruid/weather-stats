"""Keeps the database in step with Home Assistant.

On every (re)connect it fetches what is missing: the long-term statistics (hourly mean/min/max, kept by
Home Assistant for as long as the sensor has existed) and the raw history (kept for the recorder's
retention, 10 days by default). After that it follows the sensors live and asks for new statistics
once an hour.
"""
import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, Optional

import db
from config import Settings
from ha import HAClient, HAError, parse_entities_event, parse_history, parse_statistics

log = logging.getLogger("collector")

FIRST_START = 946684800  # 2000-01-01; Home Assistant returns what it has from there
HISTORY_DAYS = 10
HEARTBEAT = 600          # a sensor that doesn't change sends nothing, so note its value this often
STATS_EVERY = 3600


@dataclass
class State:
    connected: bool = False
    last_update: Optional[float] = None
    last_error: Optional[str] = None
    syncing: bool = False
    current: Dict[str, dict] = field(default_factory=dict)  # entity -> value, raw, ts, unit, name


class Collector:
    def __init__(self, settings: Settings, client_factory: Optional[Callable[[], HAClient]] = None):
        self.settings = settings
        self.entities = settings.all_entities
        self.client_factory = client_factory or (lambda: HAClient(settings.ws_url, settings.ha_token))
        self.state = State()
        self._warned = set()

    async def run(self) -> None:
        delay = 5
        while True:
            client = self.client_factory()
            try:
                await client.connect()
                self.state.connected, self.state.last_error = True, None
                delay = 5
                log.info("connected to Home Assistant, following %s", ", ".join(self.entities))
                await self.session(client)
            except asyncio.CancelledError:
                await client.close()
                raise
            except Exception as e:
                self.state.last_error = str(e) or type(e).__name__
                log.warning("Home Assistant: %s - trying again in %ss", self.state.last_error, delay)
            self.state.connected = False
            await client.close()
            await asyncio.sleep(delay)
            delay = min(delay * 2, 300)

    async def session(self, client: HAClient) -> None:
        await self.sync(client)  # before subscribing: the first live value would hide the gap in the history
        await client.subscribe({"type": "subscribe_entities", "entity_ids": self.entities}, self.on_event)
        last_beat = last_stats = time.time()
        while not client.closed:
            await asyncio.sleep(15)
            now = time.time()
            if now - last_beat >= HEARTBEAT:
                self.heartbeat()
                last_beat = now
            if now - last_stats >= STATS_EVERY:
                await self.fetch_statistics(client)
                last_stats = now
        raise HAError("forbindelsen til Home Assistant blev lukket")

    async def sync(self, client: HAClient) -> None:
        self.state.syncing = True
        try:
            await self.fetch_statistics(client)
            await self.fetch_history(client)
        finally:
            self.state.syncing = False

    async def fetch_statistics(self, client: HAClient) -> None:
        for entity in self.entities:
            last = db.last_recorder_hour(entity)
            start = FIRST_START if last is None else last + 3600
            result = await client.statistics([entity], start)
            added = db.add_hourly(entity, parse_statistics(result.get(entity)))
            if added:
                log.info("%s: %s hours from Home Assistant's statistics", entity, added)
            elif last is None and entity not in self._warned:
                self._warned.add(entity)
                log.warning("%s has no long-term statistics in Home Assistant (does it have a state_class?) "
                            "- history starts from the recorder's raw history instead", entity)

    async def fetch_history(self, client: HAClient) -> None:
        start = time.time() - HISTORY_DAYS * 86400
        for entity in self.entities:
            last = db.last_sample_ts(entity)
            result = await client.history([entity], max(start, last or 0))
            added = db.add_samples(entity, parse_history(result.get(entity)))
            if added:
                log.info("%s: %s readings from Home Assistant's history", entity, added)

    def on_event(self, event: dict) -> None:
        now = time.time()
        for change in parse_entities_event(event, now):
            entity = change["entity"]
            cur = self.state.current.setdefault(entity, {})
            attrs = change["attributes"]
            if attrs.get("unit_of_measurement"):
                cur["unit"] = attrs["unit_of_measurement"]
                db.set_meta(f"unit:{entity}", attrs["unit_of_measurement"])
            if attrs.get("device_class"):
                db.set_meta(f"class:{entity}", attrs["device_class"])
            if attrs.get("friendly_name"):
                cur["name"] = attrs["friendly_name"]
                db.set_meta(f"name:{entity}", attrs["friendly_name"])
            cur.update(value=change["value"], raw=change["raw"], ts=change["ts"])
            if change["value"] is not None:
                db.add_samples(entity, [(change["ts"], change["value"])])
            self.state.last_update = now

    def heartbeat(self) -> None:
        now = time.time()
        for entity, cur in self.state.current.items():
            if cur.get("value") is not None:
                db.add_samples(entity, [(now, cur["value"])])
