"""FastAPI REST & WebSocket server for interactive Project QUOTE simulation."""

from __future__ import annotations

import asyncio
import contextlib
import threading
from typing import Any

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from quote_platform.accounting.ledger import AccountingLedger
from quote_platform.core.config import Round1Config
from quote_platform.core.events import Event, encode_js_safe
from quote_platform.core.types import EventType
from quote_platform.evaluation.runner import adapt_agents, default_round1_agents
from quote_platform.simulation.engine import QuoteSimulationEngine


class StartRequest(BaseModel):
    seed: int | None = None
    speed: float | None = Field(default=None, gt=0.0, le=100.0)


class StepRequest(BaseModel):
    steps: int = Field(default=1, ge=1, le=500)


class ResetRequest(BaseModel):
    seed: int | None = None


class SpeedRequest(BaseModel):
    speed: float = Field(gt=0.0, le=100.0)


def _adapt_snapshot_for_frontend(
    raw: dict[str, Any],
    *,
    position_limit: int,
    paused: bool,
) -> dict[str, Any]:
    """Enrich QuoteSimulationEngine.get_ui_snapshot() to satisfy frontend/src/types.ts."""
    market = dict(raw.get("market") or {})
    if "bid_ticks" in market and "ask_ticks" in market:
        bid = int(market["bid_ticks"])
        ask = int(market["ask_ticks"])
        market["spread_ticks"] = ask - bid

    def _adapt_rfq(rfq: dict[str, Any]) -> dict[str, Any]:
        out = dict(rfq)
        if "client_side" in out and "side" not in out:
            out["side"] = out["client_side"]
        if "issued_ts" in out and "created_us" not in out:
            out["created_us"] = out["issued_ts"]
        if "deadline_ts" in out:
            out.setdefault("deadline_us", out["deadline_ts"])
            out.setdefault("deadline_sim_time_us", out["deadline_ts"])
        if "winning_price_ticks" in out and "winning_quote_ticks" not in out:
            out["winning_quote_ticks"] = out["winning_price_ticks"]
        if "winner_agent_id" in out and "winner_id" not in out:
            out["winner_id"] = out["winner_agent_id"]
        return out

    active_rfq = _adapt_rfq(raw["active_rfq"]) if raw.get("active_rfq") else None
    recent_rfqs = [_adapt_rfq(r) for r in (raw.get("recent_rfqs") or [])]

    participants: list[dict[str, Any]] = []
    for p in raw.get("participants") or []:
        row = dict(p)
        pending = int(row.get("b_pending", 0)) + int(row.get("s_pending", 0))
        row.setdefault("pending_qty", pending)
        row.setdefault("inventory_limit", position_limit)
        row.setdefault("max_inventory", position_limit)
        row.setdefault("risk_limit", position_limit)
        row.setdefault("cash_subunits", row.get("cash"))
        row.setdefault("mtm_equity_subunits", row.get("equity"))
        row.setdefault("mtm_pnl_subunits", row.get("net_pnl"))
        row.setdefault("net_pnl_subunits", row.get("net_pnl"))
        row.setdefault("fees_subunits", row.get("fees_paid"))
        participants.append(row)

    leaderboard: list[dict[str, Any]] = []
    for rank, entry in enumerate(raw.get("leaderboard") or [], start=1):
        row = dict(entry)
        row.setdefault("rank", rank)
        row.setdefault("inventory_limit", position_limit)
        row.setdefault("cash_subunits", row.get("cash"))
        row.setdefault("mtm_equity_subunits", row.get("equity"))
        row.setdefault("mtm_pnl_subunits", row.get("net_pnl"))
        row.setdefault("pre_settlement_pnl_subunits", row.get("pre_settlement_pnl"))
        row.setdefault("terminal_cost_subunits", row.get("terminal_cost"))
        row.setdefault("net_terminal_pnl_subunits", row.get("net_pnl"))
        row.setdefault("net_pnl_subunits", row.get("net_pnl"))
        row.setdefault("fees_subunits", row.get("fees_paid"))
        row.setdefault("fees", row.get("fees_paid"))
        leaderboard.append(row)

    recent_fills: list[dict[str, Any]] = []
    for fill in raw.get("recent_fills") or []:
        row = dict(fill)
        ts = row.get("event_ts")
        row.setdefault("sim_time_us", ts)
        row.setdefault("timestamp_us", ts)
        row.setdefault("fee_subunits", row.get("fee"))
        recent_fills.append(row)

    price_history: list[dict[str, Any]] = []
    for pt in raw.get("price_history") or []:
        row = dict(pt)
        row.setdefault("sim_time_us", row.get("ts"))
        price_history.append(row)

    session_state = str(raw.get("session_state", "CREATED"))
    if paused and session_state == "RUNNING":
        session_state = "PAUSED"

    adapted = dict(raw)
    adapted["session_state"] = session_state
    adapted["market"] = market
    adapted["active_rfq"] = active_rfq
    adapted["recent_rfqs"] = recent_rfqs
    adapted["participants"] = participants
    adapted["leaderboard"] = leaderboard
    adapted["recent_fills"] = recent_fills
    adapted["price_history"] = price_history
    return encode_js_safe(adapted)


def _ledger_replay_snapshot(
    events: list[Event],
    config: Round1Config,
    agent_ids: tuple[str, ...],
    upto_index: int,
    speed: float,
) -> dict[str, Any]:
    """Build a frontend-compatible snapshot purely from recorded events without agents."""
    ledger = AccountingLedger(
        agent_ids=agent_ids,
        initial_cash=config.initial_cash,
        tick_value=config.tick_value,
        instrument_id=config.instrument_id,
    )
    mid = config.initial_mid_ticks
    bid = mid - config.exchange_half_spread_ticks
    ask = mid + config.exchange_half_spread_ticks
    bid_depth = config.exchange_depth_per_side
    ask_depth = config.exchange_depth_per_side
    sim_time_us = 0
    recent_fills: list[dict[str, Any]] = []
    price_history: list[dict[str, Any]] = []
    rfqs: dict[str, dict[str, Any]] = {}
    rfq_order: list[str] = []
    session_state = "RUNNING"
    run_id: str | None = None
    last_sequence = 0

    for event in events[:upto_index]:
        p = event.payload
        run_id = event.run_id
        sim_time_us = event.event_ts
        last_sequence = event.sequence
        et = event.event_type

        if et in (EventType.MARKET_SNAPSHOT, EventType.MARKET_UPDATE):
            mid = int(p["mid_ticks"])
            bid = int(p["bid_ticks"])
            ask = int(p["ask_ticks"])
            bid_depth = int(p["bid_depth"])
            ask_depth = int(p["ask_depth"])
            ledger.update_drawdown(mid)
            price_history.append(
                {
                    "sequence": event.sequence,
                    "sim_time_us": event.event_ts,
                    "mid_ticks": mid,
                    "bid_ticks": bid,
                    "ask_ticks": ask,
                }
            )
        elif et is EventType.RFQ_OPENED:
            rid = str(p["rfq_id"])
            rfq_order.append(rid)
            rfqs[rid] = {
                "rfq_id": rid,
                "client_side": p["client_side"],
                "qty": p["qty"],
                "issued_ts": p["issued_ts"],
                "deadline_ts": p["deadline_ts"],
                "status": "OPEN",
            }
        elif et is EventType.RFQ_CLOSED:
            rid = str(p["rfq_id"])
            rfq = rfqs.get(rid)
            if rfq is not None:
                rfq["status"] = p["status"]
                rfq["winner_agent_id"] = p.get("winner_agent_id")
                rfq["winning_price_ticks"] = p.get("winning_price_ticks")
        elif et is EventType.FILL:
            ledger.apply_fill(
                fill_id=str(p["fill_id"]),
                event_ts=event.event_ts,
                venue=str(p["venue"]),
                agent_id=str(p["agent_id"]),
                counterparty=str(p["counterparty"]),
                signed_qty=int(p["signed_qty"]),
                price_ticks=int(p["price_ticks"]),
                fee=int(p["fee"]),
                is_settlement=bool(p.get("is_settlement", False)),
                mark_ticks=mid,
            )
            recent_fills.append(
                {
                    "fill_id": p["fill_id"],
                    "event_ts": event.event_ts,
                    "venue": p["venue"],
                    "agent_id": p["agent_id"],
                    "side": p.get("side", "BUY"),
                    "qty": p.get("qty", abs(int(p["signed_qty"]))),
                    "price_ticks": p["price_ticks"],
                    "fee": p["fee"],
                    "rfq_id": p.get("rfq_id"),
                }
            )
        elif et is EventType.SETTLEMENT:
            aid = str(p["agent_id"])
            signed_qty = int(p.get("signed_qty", 0))
            if "frozen_mid_ticks" in p:
                mid = int(p["frozen_mid_ticks"])
            if signed_qty != 0:
                ledger.apply_fill(
                    fill_id=str(p["fill_id"]),
                    event_ts=event.event_ts,
                    venue=str(p.get("venue", "TERMINAL_SETTLEMENT")),
                    agent_id=aid,
                    counterparty=str(p.get("counterparty", "TERMINAL_SETTLEMENT")),
                    signed_qty=signed_qty,
                    price_ticks=int(p["price_ticks"]),
                    fee=int(p["fee"]),
                    is_settlement=True,
                    mark_ticks=mid,
                )
            acc = ledger.accounts[aid]
            if p.get("pre_settlement_pnl") is not None:
                acc.pre_settlement_pnl = int(p["pre_settlement_pnl"])
            if "terminal_cost" in p:
                acc.terminal_cost = int(p["terminal_cost"])
        elif et is EventType.SESSION_ENDED:
            session_state = "FINALIZED"

    leaderboard = ledger.snapshot(mid)
    participants = [
        {
            "agent_id": aid,
            "cash": ledger.accounts[aid].cash,
            "inventory": ledger.accounts[aid].inventory,
            "net_pnl": ledger.net_pnl(aid, mid),
            "equity": ledger.equity(aid, mid),
            "fees_paid": ledger.accounts[aid].fees_paid,
            "client_volume": ledger.accounts[aid].client_volume,
            "rfq_wins": ledger.accounts[aid].rfq_wins,
            "exchange_fills": ledger.accounts[aid].exchange_fills,
            "max_drawdown": ledger.accounts[aid].max_drawdown,
            "b_pending": 0,
            "s_pending": 0,
        }
        for aid in agent_ids
    ]
    active_rfq = next(
        (rfqs[rid] for rid in reversed(rfq_order) if rfqs[rid].get("status") == "OPEN"),
        None,
    )
    raw = {
        "run_id": run_id,
        "session_state": session_state,
        "sim_time_us": sim_time_us,
        "instrument_id": config.instrument_id,
        "market": {
            "mid_ticks": mid,
            "bid_ticks": bid,
            "ask_ticks": ask,
            "bid_depth": bid_depth,
            "ask_depth": ask_depth,
        },
        "active_rfq": active_rfq,
        "recent_rfqs": [rfqs[rid] for rid in rfq_order[-20:]],
        "participants": participants,
        "leaderboard": leaderboard,
        "recent_fills": recent_fills[-30:],
        "price_history": price_history[-200:],
        "last_sequence": last_sequence,
        "replay_mode": True,
        "speed": speed,
        "seed": config.master_seed,
        "config_hash": config.config_hash(),
    }
    return _adapt_snapshot_for_frontend(
        raw,
        position_limit=config.position_limit,
        paused=False,
    )


class SimulationController:
    """Thread-safe and asyncio-safe controller managing the active simulation session."""

    def __init__(self, base_config: Round1Config | None = None) -> None:
        self._base_config = base_config or Round1Config()
        self._lock = threading.Lock()
        self._speed: float = 1.0
        self._paused: bool = True
        self._replay_mode: bool = False
        self._replay_index: int = 0
        self._recorded_events: list[Event] = []
        self._subscribers: set[WebSocket] = set()
        self._runner_task: asyncio.Task[None] | None = None
        self._engine: QuoteSimulationEngine = self._build_engine(self._base_config)

    def _build_engine(self, config: Round1Config) -> QuoteSimulationEngine:
        agents = adapt_agents(default_round1_agents(), config)
        engine = QuoteSimulationEngine(config, agents)
        engine.initialize()
        return engine

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            if self._replay_mode and self._recorded_events:
                return _ledger_replay_snapshot(
                    self._recorded_events,
                    self._engine.config,
                    self._engine.agent_ids,
                    self._replay_index,
                    self._speed,
                )
            raw = self._engine.get_ui_snapshot(
                replay_mode=self._replay_mode,
                speed=self._speed,
            )
            return _adapt_snapshot_for_frontend(
                raw,
                position_limit=self._engine.config.position_limit,
                paused=self._paused,
            )

    def events_after(self, after_sequence: int) -> list[dict[str, Any]]:
        with self._lock:
            events = [e for e in self._engine.events if e.sequence > after_sequence]
        return [encode_js_safe(e.model_dump(mode="json")) for e in events]

    def recovery_bundle(
        self,
        after_sequence: int,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Capture coherent catch-up events and snapshot under a single lock acquisition."""
        with self._lock:
            if self._replay_mode and self._recorded_events:
                visible_events = self._recorded_events[: self._replay_index]
                snap = _ledger_replay_snapshot(
                    self._recorded_events,
                    self._engine.config,
                    self._engine.agent_ids,
                    self._replay_index,
                    self._speed,
                )
            else:
                visible_events = self._engine.events
                raw = self._engine.get_ui_snapshot(
                    replay_mode=self._replay_mode,
                    speed=self._speed,
                )
                snap = _adapt_snapshot_for_frontend(
                    raw,
                    position_limit=self._engine.config.position_limit,
                    paused=self._paused,
                )
            snap_seq = int(snap["last_sequence"])
            events = [
                encode_js_safe(e.model_dump(mode="json"))
                for e in visible_events
                if after_sequence < e.sequence <= snap_seq
            ]
        return events, snap

    async def broadcast(self, msg_type: str, data: Any) -> None:
        payload = encode_js_safe({"type": msg_type, "data": data})
        dead: list[WebSocket] = []
        for ws in list(self._subscribers):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._subscribers.discard(ws)

    def _cancel_runner(self) -> None:
        if self._runner_task is not None and not self._runner_task.done():
            self._runner_task.cancel()
        self._runner_task = None

    def _ensure_runner(self) -> None:
        if self._runner_task is None or self._runner_task.done():
            self._runner_task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        try:
            while True:
                with self._lock:
                    paused = self._paused
                    replay_mode = self._replay_mode
                    speed = self._speed
                if paused:
                    await asyncio.sleep(0.05)
                    continue

                if replay_mode:
                    with self._lock:
                        total = len(self._recorded_events)
                        if self._replay_index >= total:
                            self._paused = True
                            snap = _ledger_replay_snapshot(
                                self._recorded_events,
                                self._engine.config,
                                self._engine.agent_ids,
                                self._replay_index,
                                self._speed,
                            )
                            done = True
                        else:
                            step_stride = max(1, int(speed * 2))
                            self._replay_index = min(total, self._replay_index + step_stride)
                            snap = _ledger_replay_snapshot(
                                self._recorded_events,
                                self._engine.config,
                                self._engine.agent_ids,
                                self._replay_index,
                                self._speed,
                            )
                            done = self._replay_index >= total
                    await self.broadcast("snapshot", snap)
                    if done:
                        break
                    await asyncio.sleep(max(0.02, 0.1 / max(speed, 0.1)))
                    continue

                with self._lock:
                    has_more = self._engine.step_event()
                    if not has_more:
                        self._recorded_events = list(self._engine.events)
                        self._paused = True
                    raw = self._engine.get_ui_snapshot(
                        replay_mode=False,
                        speed=self._speed,
                    )
                    snap = _adapt_snapshot_for_frontend(
                        raw,
                        position_limit=self._engine.config.position_limit,
                        paused=self._paused,
                    )
                await self.broadcast("snapshot", snap)
                if not has_more:
                    break
                await asyncio.sleep(max(0.01, 0.08 / max(speed, 0.1)))
        except asyncio.CancelledError:
            return

    async def start(self, seed: int | None = None, speed: float | None = None) -> dict[str, Any]:
        with self._lock:
            if speed is not None:
                self._speed = float(speed)
            if seed is not None:
                cfg = self._base_config.model_copy(update={"master_seed": int(seed)})
                self._engine = self._build_engine(cfg)
                self._recorded_events = []
                self._replay_index = 0
            self._replay_mode = False
            self._paused = False
        snap = self.snapshot()
        await self.broadcast("snapshot", snap)
        self._ensure_runner()
        return snap

    async def pause(self) -> dict[str, Any]:
        with self._lock:
            self._paused = True
        snap = self.snapshot()
        await self.broadcast("snapshot", snap)
        return snap

    async def resume(self) -> dict[str, Any]:
        with self._lock:
            self._paused = False
        snap = self.snapshot()
        await self.broadcast("snapshot", snap)
        self._ensure_runner()
        return snap

    async def step(self, steps: int = 1) -> dict[str, Any]:
        with self._lock:
            self._paused = True
            if self._replay_mode and self._recorded_events:
                self._replay_index = min(len(self._recorded_events), self._replay_index + steps)
            else:
                for _ in range(steps):
                    has_more = self._engine.step_event()
                    if not has_more:
                        self._recorded_events = list(self._engine.events)
                        break
        snap = self.snapshot()
        await self.broadcast("snapshot", snap)
        return snap

    async def reset(self, seed: int | None = None) -> dict[str, Any]:
        self._cancel_runner()
        with self._lock:
            target_seed = self._engine.config.master_seed if seed is None else int(seed)
            cfg = self._base_config.model_copy(update={"master_seed": target_seed})
            self._engine = self._build_engine(cfg)
            self._recorded_events = []
            self._replay_mode = False
            self._replay_index = 0
            self._paused = True
        snap = self.snapshot()
        await self.broadcast("snapshot", snap)
        return snap

    async def set_speed(self, speed: float) -> dict[str, Any]:
        with self._lock:
            self._speed = float(speed)
        snap = self.snapshot()
        await self.broadcast("snapshot", snap)
        return snap

    async def replay(self) -> dict[str, Any]:
        self._cancel_runner()
        with self._lock:
            if not self._recorded_events:
                # Finish current engine run to obtain a canonical recorded event stream.
                while self._engine.step_event():
                    pass
                self._recorded_events = list(self._engine.events)
            self._replay_mode = True
            self._replay_index = 0
            self._paused = False
        snap = self.snapshot()
        await self.broadcast("snapshot", snap)
        self._ensure_runner()
        return snap

    def register(self, ws: WebSocket) -> None:
        self._subscribers.add(ws)

    def unregister(self, ws: WebSocket) -> None:
        self._subscribers.discard(ws)


controller = SimulationController()

app = FastAPI(title="Project QUOTE API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {"status": "ok"}


@app.get("/api/state")
async def get_state() -> dict[str, Any]:
    return controller.snapshot()


@app.post("/api/control/start")
async def control_start(body: StartRequest | None = None) -> dict[str, Any]:
    req = body or StartRequest()
    return await controller.start(seed=req.seed, speed=req.speed)


@app.post("/api/control/pause")
async def control_pause() -> dict[str, Any]:
    return await controller.pause()


@app.post("/api/control/resume")
async def control_resume() -> dict[str, Any]:
    return await controller.resume()


@app.post("/api/control/step")
async def control_step(body: StepRequest | None = None) -> dict[str, Any]:
    req = body or StepRequest()
    return await controller.step(steps=req.steps)


@app.post("/api/control/reset")
async def control_reset(body: ResetRequest | None = None) -> dict[str, Any]:
    req = body or ResetRequest()
    return await controller.reset(seed=req.seed)


@app.post("/api/control/speed")
async def control_speed(body: SpeedRequest) -> dict[str, Any]:
    return await controller.set_speed(speed=body.speed)


@app.post("/api/control/replay")
async def control_replay() -> dict[str, Any]:
    return await controller.replay()


@app.websocket("/ws")
async def websocket_endpoint(
    ws: WebSocket,
    after_sequence: int = Query(default=0, ge=0),
) -> None:
    await ws.accept()
    try:
        cursor = after_sequence
        events, snap = controller.recovery_bundle(cursor)
        if cursor > 0:
            for ev in events:
                await ws.send_json({"type": "event", "data": ev})
                cursor = int(ev["sequence"])
        await ws.send_json({"type": "snapshot", "data": snap})
        cursor = int(snap["last_sequence"])

        # Drain any events committed during async recovery before subscribing
        # so live broadcasts can never interrupt recovery or create sequence gaps.
        while True:
            tail, tail_snap = controller.recovery_bundle(cursor)
            if not tail:
                controller.register(ws)
                break
            for ev in tail:
                await ws.send_json({"type": "event", "data": ev})
                cursor = int(ev["sequence"])
            await ws.send_json({"type": "snapshot", "data": tail_snap})
            cursor = int(tail_snap["last_sequence"])

        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    finally:
        with contextlib.suppress(Exception):
            controller.unregister(ws)
