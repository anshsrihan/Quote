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


def test_ui_attached_matches_headless_canonical_result() -> None:
    cfg = Round1Config(master_seed=10005)
    headless_engine = QuoteSimulationEngine(cfg, adapt_agents(default_round1_agents(), cfg))
    headless_result = headless_engine.run_to_completion()

    with TestClient(app) as client:
        client.post("/api/control/reset", json={"seed": 10005})
        # Drive entire session through REST while a WS client is connected.
        with client.websocket_connect("/ws?after_sequence=0") as ws:
            _ = ws.receive_json()
            for _ in range(250):
                st = client.post("/api/control/step", json={"steps": 10}).json()
                if st["session_state"] == "FINALIZED":
                    break
            assert st["session_state"] == "FINALIZED"

        # Compare leaderboard economics exactly against headless run.
        ui_board = {row["agent_id"]: row for row in st["leaderboard"]}
        hl_board = {row["agent_id"]: row for row in headless_result.leaderboard}
        assert set(ui_board.keys()) == set(hl_board.keys())
        for aid, hl_row in hl_board.items():
            ui_row = ui_board[aid]
            assert str(ui_row["cash"]) == str(hl_row["cash"])
            assert int(ui_row["inventory"]) == int(hl_row["inventory"])
            assert str(ui_row["net_pnl"]) == str(hl_row["net_pnl"])
            assert int(ui_row["rfq_wins"]) == int(hl_row["rfq_wins"])
            assert str(ui_row["max_drawdown"]) == str(hl_row["max_drawdown"])

        # Trigger replay mode on completed session.
        replay_resp = client.post("/api/control/replay")
        assert replay_resp.status_code == 200
        assert replay_resp.json()["replay_mode"] is True
