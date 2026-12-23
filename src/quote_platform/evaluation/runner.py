"""Deterministic multi-seed evaluation and sensitivity suite for Project QUOTE."""

from __future__ import annotations

import math
import random
import statistics
import time
import tracemalloc
from collections.abc import Callable, Sequence
from typing import Any

from agents.base import AgentObservationBatch as StrategyObservationBatch
from agents.baseline.fixed_spread import AbstainingAgent, FixedSpreadAgent
from agents.primary.inventory_aware import Round1PrimaryAgent
from quote_platform.core.actions import AgentAction
from quote_platform.core.config import Round1Config
from quote_platform.simulation.engine import (
    AgentObservationBatch as EngineObservationBatch,
)
from quote_platform.simulation.engine import (
    QuoteSimulationEngine,
    TradingAgent,
)
from quote_platform.simulation.replay import replay_from_events

_BASELINES: tuple[str, ...] = ("fixed_tight", "fixed_wide", "abstain_ctrl")


class _StrategyAdapter:
    """Adapt agents.base.TradingAgent to quote_platform.simulation.engine.TradingAgent."""

    def __init__(self, inner: Any, config: Round1Config) -> None:
        self._inner = inner
        self._config = config
        self.agent_id: str = str(inner.agent_id)
        self._started = False

    def _ensure_started(self) -> None:
        if self._started:
            return
        self._started = True
        hook = getattr(self._inner, "on_session_start", None)
        if callable(hook):
            rng = random.Random(f"{self._config.master_seed}:{self.agent_id}")
            hook(
                run_id=f"run-{self._config.config_hash()[:12]}-{self._config.master_seed}",
                instrument_id=self._config.instrument_id,
                config=self._config.model_dump(mode="json"),
                rng=rng,
            )

    def on_observations(self, batch: EngineObservationBatch) -> Sequence[AgentAction]:
        self._ensure_started()
        if hasattr(self._inner, "strategy_name"):
            strategy_batch = StrategyObservationBatch(
                decision_ts=batch.sim_time_us,
                instrument_id=batch.instrument_id,
                events=batch.events,
                last_mid_ticks=batch.last_mid_ticks,
                last_bid_ticks=batch.last_bid_ticks,
                last_ask_ticks=batch.last_ask_ticks,
                last_bid_depth=batch.last_bid_depth,
                last_ask_depth=batch.last_ask_depth,
                inventory=batch.inventory,
                cash=batch.cash,
                position_limit=batch.position_limit,
                b_pending=batch.b_pending,
                s_pending=batch.s_pending,
                action_latency_us=self._config.action_latency_us,
            )
            return self._inner.on_observations(strategy_batch)
        return self._inner.on_observations(batch)

    def on_session_end(self, summary: dict[str, Any]) -> None:
        hook = getattr(self._inner, "on_session_end", None)
        if callable(hook):
            hook(summary)


def adapt_agents(agents: Sequence[Any], config: Round1Config) -> list[TradingAgent]:
    """Wrap agents so both engine and agents.base TradingAgent protocols work seamlessly."""
    return [_StrategyAdapter(agent, config) for agent in agents]


def default_round1_agents() -> list[TradingAgent]:
    """Return the 4 canonical Round 1 competitors."""
    return [
        Round1PrimaryAgent(agent_id="primary_mm"),  # type: ignore[list-item]
        FixedSpreadAgent(half_spread_ticks=1, agent_id="fixed_tight"),  # type: ignore[list-item]
        FixedSpreadAgent(half_spread_ticks=2, agent_id="fixed_wide"),  # type: ignore[list-item]
        AbstainingAgent(agent_id="abstain_ctrl"),  # type: ignore[list-item]
    ]


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = (len(sorted_values) - 1) * pct
    low = math.floor(pos)
    high = math.ceil(pos)
    if low == high:
        return sorted_values[low]
    frac = pos - low
    return sorted_values[low] * (1.0 - frac) + sorted_values[high] * frac


def _paired_ci_95(diffs: list[float]) -> dict[str, float]:
    n = len(diffs)
    if n == 0:
        return {"mean_diff": 0.0, "std_diff": 0.0, "ci95_half_width": 0.0, "low": 0.0, "high": 0.0}
    mean_d = statistics.fmean(diffs)
    std_d = statistics.stdev(diffs) if n > 1 else 0.0
    half = 1.96 * std_d / math.sqrt(n) if n > 1 else 0.0
    return {
        "mean_diff": mean_d,
        "std_diff": std_d,
        "ci95_half_width": half,
        "low": mean_d - half,
        "high": mean_d + half,
    }


def run_single_session(
    config: Round1Config,
    agent_factory: Callable[[], list[TradingAgent]] = default_round1_agents,
) -> dict[str, Any]:
    """Run one deterministic simulation session and verify full ledger-only replay parity."""
    raw_agents = agent_factory()
    agents = adapt_agents(raw_agents, config)
    engine = QuoteSimulationEngine(config, agents)
    result = engine.run_to_completion()

    replay = replay_from_events(result.events, config, engine.agent_ids)
    if replay["leaderboard"] != result.leaderboard:
        raise ValueError(
            f"Replay mismatch for seed={config.master_seed}: "
            f"live={result.leaderboard} replay={replay['leaderboard']}"
        )

    return {
        "run_id": result.run_id,
        "seed": config.master_seed,
        "config_hash": result.config_hash,
        "event_hash": result.event_hash,
        "event_count": result.event_count,
        "final_mid_ticks": result.final_mid_ticks,
        "leaderboard": result.leaderboard,
        "replay_verified": True,
    }


def evaluate_seeds(
    base_config: Round1Config,
    seeds: Sequence[int],
    agent_factory: Callable[[], list[TradingAgent]] = default_round1_agents,
) -> dict[str, Any]:
    """Evaluate competitors across multiple deterministic seeds with replay verification."""
    seed_list = [int(s) for s in seeds]
    if not seed_list:
        raise ValueError("seeds must not be empty")

    per_agent_rows: dict[str, list[dict[str, Any]]] = {}
    pnl_by_seed: dict[int, dict[str, float]] = {}
    total_events = 0

    tracemalloc.start()
    t0 = time.perf_counter()
    try:
        for seed in seed_list:
            cfg = base_config.model_copy(update={"master_seed": seed})
            session = run_single_session(cfg, agent_factory=agent_factory)
            total_events += int(session["event_count"])
            seed_pnls: dict[str, float] = {}
            for row in session["leaderboard"]:
                aid = str(row["agent_id"])
                per_agent_rows.setdefault(aid, []).append(row)
                seed_pnls[aid] = float(row["net_pnl"])
            pnl_by_seed[seed] = seed_pnls
        elapsed_sec = time.perf_counter() - t0
        _, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    agents_summary: dict[str, dict[str, float]] = {}
    for aid, rows in sorted(per_agent_rows.items()):
        pnls = sorted(float(r["net_pnl"]) for r in rows)
        pre_pnls = [
            float(r["pre_settlement_pnl"])
            for r in rows
            if r.get("pre_settlement_pnl") is not None
        ]
        agents_summary[aid] = {
            "mean_net_terminal_pnl": statistics.fmean(pnls),
            "median_pnl": statistics.median(pnls),
            "std": statistics.stdev(pnls) if len(pnls) > 1 else 0.0,
            "p05": _percentile(pnls, 0.05),
            "p95": _percentile(pnls, 0.95),
            "min": pnls[0],
            "max": pnls[-1],
            "mean_pre_settlement_pnl": statistics.fmean(pre_pnls) if pre_pnls else 0.0,
            "mean_terminal_cost": statistics.fmean(float(r["terminal_cost"]) for r in rows),
            "mean_fees": statistics.fmean(float(r["fees_paid"]) for r in rows),
            "mean_client_volume": statistics.fmean(float(r["client_volume"]) for r in rows),
            "mean_rfq_wins": statistics.fmean(float(r["rfq_wins"]) for r in rows),
            "mean_max_drawdown": statistics.fmean(float(r["max_drawdown"]) for r in rows),
        }

    paired_vs_baselines: dict[str, dict[str, float]] = {}
    if "primary_mm" in per_agent_rows:
        for baseline in _BASELINES:
            if baseline not in per_agent_rows:
                continue
            diffs = [
                pnl_by_seed[seed]["primary_mm"] - pnl_by_seed[seed][baseline]
                for seed in seed_list
            ]
            paired_vs_baselines[f"primary_mm_vs_{baseline}"] = _paired_ci_95(diffs)

    return {
        "seed_count": len(seed_list),
        "seeds_range": {"start": min(seed_list), "end": max(seed_list)},
        "config_hash": base_config.config_hash(),
        "replay_verified_all": True,
        "agents": agents_summary,
        "paired_comparisons": paired_vs_baselines,
        "performance": {
            "total_events": total_events,
            "elapsed_sec": elapsed_sec,
            "events_per_sec": (total_events / elapsed_sec) if elapsed_sec > 0 else 0.0,
            "peak_memory_bytes": peak_bytes,
            "peak_memory_mb": peak_bytes / (1024 * 1024),
        },
    }


def run_sensitivity_suite(
    base_config: Round1Config,
    seeds: Sequence[int],
) -> dict[str, Any]:
    """Run exchange-cost/liquidity and terminal-penalty sensitivity regimes."""
    exchange_regimes: list[tuple[int, int]] = [(0, 40), (1, 20), (5, 5)]
    terminal_regimes: list[tuple[int, int]] = [(0, 0), (2, 0), (5, 10)]

    exchange_results: list[dict[str, Any]] = []
    for fee, depth in exchange_regimes:
        cfg = base_config.model_copy(
            update={
                "exchange_fee_per_lot": fee,
                "exchange_depth_per_side": depth,
            }
        )
        exchange_results.append(
            {
                "regime": {"exchange_fee_per_lot": fee, "exchange_depth_per_side": depth},
                "evaluation": evaluate_seeds(cfg, seeds),
            }
        )

    terminal_results: list[dict[str, Any]] = []
    for h_terminal, f_terminal in terminal_regimes:
        cfg = base_config.model_copy(
            update={
                "terminal_half_spread_ticks": h_terminal,
                "terminal_fee_per_lot": f_terminal,
            }
        )
        terminal_results.append(
            {
                "regime": {
                    "terminal_half_spread_ticks": h_terminal,
                    "terminal_fee_per_lot": f_terminal,
                },
                "evaluation": evaluate_seeds(cfg, seeds),
            }
        )

    return {
        "exchange_cost_liquidity_regimes": exchange_results,
        "terminal_penalty_regimes": terminal_results,
    }
