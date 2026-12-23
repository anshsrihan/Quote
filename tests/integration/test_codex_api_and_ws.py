"""API, WebSocket reconnection, replay, and UI-off invariance tests (Codex P0)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from quote_platform.api.server import app
from quote_platform.core.config import Round1Config
from quote_platform.evaluation.runner import adapt_agents, default_round1_agents
from quote_platform.simulation.engine import QuoteSimulationEngine


def test_api_lifecycle_ws_reconnect_and_reset() -> None:
    with TestClient(app) as client:
        reset_resp = client.post("/api/control/reset", json={"seed": 42})
        assert reset_resp.status_code == 200
        initial = reset_resp.json()
        assert initial["seed"] == 42
        run_id = initial["run_id"]

        # First WS connection captures initial events from sequence 0.
        with client.websocket_connect("/ws?after_sequence=0") as ws1:
            msg1 = ws1.receive_json()
            assert msg1["type"] == "snapshot"
            last_seq = int(msg1["data"]["last_sequence"])

            step1 = client.post("/api/control/step", json={"steps": 10})
            assert step1.status_code == 200
            after_step1 = step1.json()
            assert after_step1["last_sequence"] > last_seq
            assert after_step1["run_id"] == run_id

        # Disconnect occurred; reconnect using after_sequence=last_seq.
        with client.websocket_connect(f"/ws?after_sequence={last_seq}") as ws2:
            replayed_seqs: list[int] = []
            snap2 = None
            for _ in range(100):
                msg2 = ws2.receive_json()
                if msg2["type"] == "event":
                    replayed_seqs.append(int(msg2["data"]["sequence"]))
                elif msg2["type"] == "snapshot":
                    snap2 = msg2["data"]
                    break
            assert snap2 is not None
            assert snap2["last_sequence"] >= after_step1["last_sequence"]
            # Catch-up events must be strictly monotonic and strictly after last_seq.
            assert replayed_seqs == sorted(set(replayed_seqs))
            assert all(s > last_seq for s in replayed_seqs)

            step2 = client.post("/api/control/step", json={"steps": 10})
            assert step2.status_code == 200
            after_step2 = step2.json()
            assert after_step2["last_sequence"] >= after_step1["last_sequence"]

        # Reset produces a fresh clean run with lower sequence than mid-session.
        reset2 = client.post("/api/control/reset", json={"seed": 43})
        assert reset2.status_code == 200
        assert reset2.json()["seed"] == 43
        assert reset2.json()["last_sequence"] <= after_step2["last_sequence"]


def test_seed_10005_lossless_ws_backlog_recovery_and_full_replay() -> None:
    """Codex P0: WS catch-up delivers every contiguous sequence > after_sequence (>200 events)."""
    cfg = Round1Config(master_seed=10005)
    headless_engine = QuoteSimulationEngine(cfg, adapt_agents(default_round1_agents(), cfg))
    headless_result = headless_engine.run_to_completion()
    expected_last_seq = headless_result.events[-1].sequence
    assert expected_last_seq > 200

    with TestClient(app) as client:
        client.post("/api/control/reset", json={"seed": 10005})
        # Drive entire session to FINALIZED via REST (no WS attached).
        st = None
        for _ in range(300):
            st = client.post("/api/control/step", json={"steps": 10}).json()
            if st["session_state"] == "FINALIZED":
                break
        assert st is not None
        assert st["session_state"] == "FINALIZED"

        # Compare COMPLETE normalized UI leaderboard vs headless leaderboard.
        ui_board = {row["agent_id"]: row for row in st["leaderboard"]}
        hl_board = {row["agent_id"]: row for row in headless_result.leaderboard}
        assert set(ui_board.keys()) == set(hl_board.keys())
        for aid, hl_row in hl_board.items():
            ui_row = ui_board[aid]
            for field, hl_val in hl_row.items():
                assert field in ui_row, f"Missing field {field} in UI leaderboard"
                assert str(ui_row[field]) == str(hl_val), (
                    f"{aid}.{field}: {ui_row[field]} != {hl_val}"
                )

        # Reconnect with after_sequence=1: MUST recover EVERY sequence 2..expected_last_seq.
        with client.websocket_connect("/ws?after_sequence=1") as ws:
            recovered: list[int] = []
            snap = None
            while True:
                msg = ws.receive_json()
                if msg["type"] == "event":
                    recovered.append(int(msg["data"]["sequence"]))
                elif msg["type"] == "snapshot":
                    snap = msg["data"]
                    break
            assert snap is not None
            assert recovered == list(range(2, expected_last_seq + 1))

        # Activate replay and advance it to completion.
        replay_resp = client.post("/api/control/replay")
        assert replay_resp.status_code == 200
        assert replay_resp.json()["replay_mode"] is True

        replay_st = replay_resp.json()
        for _ in range(300):
            if replay_st["session_state"] == "FINALIZED":
                break
            replay_st = client.post("/api/control/step", json={"steps": 10}).json()
        assert replay_st["session_state"] == "FINALIZED"

        # Replay final leaderboard economics must match headless exactly.
        rp_board = {row["agent_id"]: row for row in replay_st["leaderboard"]}
        for aid, hl_row in hl_board.items():
            rp_row = rp_board[aid]
            for field, hl_val in hl_row.items():
                assert field in rp_row, f"Missing field {field} in replay leaderboard"
                assert str(rp_row[field]) == str(hl_val), (
                    f"replay {aid}.{field}: {rp_row[field]} != {hl_val}"
                )


def test_ws_concurrent_advancement_maintains_coherent_recovery_boundary() -> None:
    """Codex P0: advancing simulation during WS catch-up must never interleave or drop events."""
    import asyncio

    from quote_platform.api.server import controller, websocket_endpoint

    class _SlowFakeWS:
        def __init__(self, trigger_step: bool) -> None:
            self.sent: list[dict] = []
            self._triggered = not trigger_step

        async def accept(self) -> None:
            return None

        async def send_json(self, payload: dict) -> None:
            self.sent.append(payload)
            if not self._triggered and payload["type"] == "event":
                self._triggered = True
                # Advance simulation while recovery is mid-stream.
                await controller.step(steps=5)

        async def receive_text(self) -> str:
            raise asyncio.CancelledError

    async def _run() -> None:
        await controller.reset(seed=10005)
        await controller.step(steps=3)
        start_cursor = 1
        ws = _SlowFakeWS(trigger_step=True)
        await websocket_endpoint(ws, after_sequence=start_cursor)  # type: ignore[arg-type]

        # Extract sequences from ALL recovered event frames and verify exact contiguity
        # up to the final snapshot's declared last_sequence with zero premature snapshots.
        recovered_seqs: list[int] = []
        last_snap_seq = 0
        for msg in ws.sent:
            if msg["type"] == "event":
                seq = int(msg["data"]["sequence"])
                assert seq > last_snap_seq, f"Event {seq} arrived after snapshot {last_snap_seq}"
                recovered_seqs.append(seq)
            elif msg["type"] == "snapshot":
                last_snap_seq = int(msg["data"]["last_sequence"])

        assert last_snap_seq > start_cursor
        assert last_snap_seq == int(controller.snapshot()["last_sequence"])
        assert recovered_seqs == list(range(start_cursor + 1, last_snap_seq + 1))

    asyncio.run(_run())


def test_ws_paused_replay_recovery_respects_visible_prefix_and_terminates() -> None:
    """Codex P0: replay recovery must never leak future events or loop when paused."""
    import asyncio

    from quote_platform.api.server import controller, websocket_endpoint

    class _BoundedWS:
        def __init__(self) -> None:
            self.sent: list[dict] = []

        async def accept(self) -> None:
            return None

        async def send_json(self, payload: dict) -> None:
            self.sent.append(payload)
            assert len(self.sent) <= 50, "Non-terminating replay recovery loop detected"

        async def receive_text(self) -> str:
            raise asyncio.CancelledError

    async def _run() -> None:
        await controller.reset(seed=10005)
        for _ in range(300):
            st = await controller.step(steps=10)
            if st["session_state"] == "FINALIZED":
                break
        await controller.replay()
        await controller.pause()
        # Advance replay to exactly sequence 3 (partial prefix of 232 events).
        st_rp = await controller.step(steps=2)
        visible_seq = int(st_rp["last_sequence"])
        assert visible_seq < 20

        # Cursor already equals visible_seq -> empty tail, single snapshot, terminates!
        tail, snap = controller.recovery_bundle(visible_seq)
        assert tail == []
        assert int(snap["last_sequence"]) == visible_seq

        # Cursor before visible_seq -> only 2..visible_seq, zero future events!
        ws = _BoundedWS()
        await websocket_endpoint(ws, after_sequence=1)  # type: ignore[arg-type]
        seqs = [int(m["data"]["sequence"]) for m in ws.sent if m["type"] == "event"]
        snaps = [int(m["data"]["last_sequence"]) for m in ws.sent if m["type"] == "snapshot"]
        assert seqs == list(range(2, visible_seq + 1))
        assert snaps == [visible_seq]

    asyncio.run(_run())
