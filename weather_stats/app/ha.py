"""A small client for Home Assistant's websocket API, plus parsers for the messages it sends."""
import asyncio
import itertools
import json
import logging
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple

log = logging.getLogger("ha")


class HAError(Exception):
    pass


class HAClient:
    def __init__(self, ws_url: str, token: str):
        self.ws_url, self.token = ws_url, token
        self._ws = None
        self._ids = itertools.count(1)
        self._pending: Dict[int, asyncio.Future] = {}
        self._handlers: Dict[int, Callable] = {}
        self._reader: Optional[asyncio.Task] = None

    async def connect(self) -> None:
        import websockets  # imported here so the parsers below work without it

        self._ws = await websockets.connect(self.ws_url, max_size=None, open_timeout=20)
        first = json.loads(await self._ws.recv())
        if first.get("type") == "auth_required":
            await self._ws.send(json.dumps({"type": "auth", "access_token": self.token}))
            reply = json.loads(await self._ws.recv())
            if reply.get("type") != "auth_ok":
                raise HAError(f"Home Assistant afviste adgangen: {reply.get('message') or reply.get('type')}")
        self._reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        error: Exception = HAError("forbindelsen til Home Assistant blev lukket")
        try:
            async for raw in self._ws:
                msg = json.loads(raw)
                if msg.get("type") == "result":
                    fut = self._pending.pop(msg.get("id"), None)
                    if fut and not fut.done():
                        if msg.get("success"):
                            fut.set_result(msg.get("result"))
                        else:
                            err = msg.get("error") or {}
                            fut.set_exception(HAError(f"{err.get('code')}: {err.get('message')}"))
                elif msg.get("type") == "event":
                    handler = self._handlers.get(msg.get("id"))
                    if handler:
                        try:
                            handler(msg.get("event") or {})
                        except Exception:  # one bad event must not stop the stream
                            log.exception("event handler failed")
        except Exception as e:
            error = e
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(error)
        self._pending.clear()

    @property
    def closed(self) -> bool:
        return self._reader is None or self._reader.done()

    async def wait_closed(self) -> None:
        if self._reader:
            await asyncio.shield(self._reader)

    async def call(self, msg: dict, timeout: float = 120):
        if self.closed:
            raise HAError("ikke forbundet til Home Assistant")
        msg_id = next(self._ids)
        fut = asyncio.get_running_loop().create_future()
        self._pending[msg_id] = fut
        await self._ws.send(json.dumps({**msg, "id": msg_id}))
        return await asyncio.wait_for(fut, timeout)

    async def subscribe(self, msg: dict, handler: Callable) -> None:
        msg_id = next(self._ids)
        self._handlers[msg_id] = handler
        fut = asyncio.get_running_loop().create_future()
        self._pending[msg_id] = fut
        await self._ws.send(json.dumps({**msg, "id": msg_id}))
        await asyncio.wait_for(fut, 30)

    async def close(self) -> None:
        if self._ws is not None:
            await self._ws.close()
        if self._reader:
            self._reader.cancel()

    # --- the calls the collector makes -----------------------------------------------------------

    async def statistics(self, entities: List[str], start: float) -> dict:
        return await self.call({
            "type": "recorder/statistics_during_period",
            "start_time": iso(start),
            "statistic_ids": entities,
            "period": "hour",
            "types": ["mean", "min", "max", "state"],
        }, timeout=300) or {}

    async def history(self, entities: List[str], start: float) -> dict:
        return await self.call({
            "type": "history/history_during_period",
            "start_time": iso(start),
            "entity_ids": entities,
            "minimal_response": True,
            "no_attributes": True,
            "significant_changes_only": False,
        }, timeout=300) or {}


# --- parsers ---------------------------------------------------------------------------------------

def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def to_float(state) -> Optional[float]:
    """A sensor state as a number; 'unknown', 'unavailable' and the like become None."""
    try:
        value = float(state)
    except (TypeError, ValueError):
        return None
    return value if value == value and abs(value) != float("inf") else None


def parse_ts(value) -> Optional[float]:
    """Home Assistant sends times as seconds, milliseconds (statistics since 2023.3) or ISO strings."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return value / 1000 if value > 1e11 else float(value)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def parse_statistics(rows: list) -> List[Tuple[int, Optional[float], Optional[float], Optional[float]]]:
    """Long-term statistics rows as (hour, mean, min, max).

    Measurement sensors (temperature) have mean/min/max. Total sensors (a rain counter) only have
    'state', the value at the end of the hour, which then stands in for all three.
    """
    out = []
    for r in rows or []:
        start = parse_ts(r.get("start"))
        if start is None:
            continue
        mean, lo, hi, state = (to_float(r.get(k)) for k in ("mean", "min", "max", "state"))
        if hi is None and lo is None and mean is None:
            mean = lo = hi = state
        elif state is not None and hi is not None:
            hi = max(hi, state)
        out.append((int(start // 3600 * 3600), mean, lo, hi))
    return out


def parse_history(items: list) -> List[Tuple[float, float]]:
    out = []
    for it in items or []:
        value = to_float(it.get("s", it.get("state")))
        ts = parse_ts(it.get("lu") or it.get("lc") or it.get("last_updated") or it.get("last_changed"))
        if value is not None and ts is not None:
            out.append((ts, value))
    return out


def parse_entities_event(event: dict, now: float) -> List[dict]:
    """Messages from subscribe_entities: 'a' holds full states (first message and new entities),
    'c' holds changes, where '+' is what was added or changed."""
    out = []
    for entity, st in (event.get("a") or {}).items():
        out.append({"entity": entity, "value": to_float(st.get("s")), "raw": st.get("s"),
                    "ts": parse_ts(st.get("lc") or st.get("lu")) or now, "attributes": st.get("a") or {},
                    "initial": True})
    for entity, change in (event.get("c") or {}).items():
        plus = change.get("+") or {}
        if "s" not in plus:
            continue  # only attributes changed
        out.append({"entity": entity, "value": to_float(plus.get("s")), "raw": plus.get("s"),
                    "ts": parse_ts(plus.get("lc") or plus.get("lu")) or now, "attributes": plus.get("a") or {},
                    "initial": False})
    return out
