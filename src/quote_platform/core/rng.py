from __future__ import annotations

import hashlib
import random
from collections.abc import Sequence

from .types import require_int


def _derive_seed(master_seed: int, *parts: str) -> int:
    material = "|".join((str(master_seed), *parts)).encode("utf-8")
    digest = hashlib.sha256(material).digest()
    return int.from_bytes(digest[:8], "big")


class SeededDomains:
    """Independent SHA-256-derived random.Random streams per simulation domain."""

    def __init__(self, master_seed: int) -> None:
        self.master_seed = require_int(
            master_seed,
            "master_seed",
            allow_zero=True,
            allow_negative=True,
        )
        self._streams: dict[str, random.Random] = {}

    def _stream(self, *parts: str) -> random.Random:
        key = "|".join(parts)
        rng = self._streams.get(key)
        if rng is None:
            rng = random.Random(_derive_seed(self.master_seed, *parts))
            self._streams[key] = rng
        return rng

    @property
    def prices(self) -> random.Random:
        return self._stream("prices")

    @property
    def rfqs(self) -> random.Random:
        return self._stream("rfqs")

    @property
    def auction_ties(self) -> random.Random:
        return self._stream("auction_ties")

    @property
    def exchange_allocation(self) -> random.Random:
        return self._stream("exchange_allocation")

    def agent(self, agent_id: str) -> random.Random:
        return self._stream("agent", agent_id)


def tie_break_winner(
    master_seed: int,
    rfq_id: str,
    tied_agent_ids: Sequence[str],
) -> str:
    """Deterministically break an RFQ tie independent of input order."""
    seed_int = require_int(
        master_seed,
        "master_seed",
        allow_zero=True,
        allow_negative=True,
    )
    if not tied_agent_ids:
        raise ValueError("tied_agent_ids must not be empty")
    sorted_ids = sorted(tied_agent_ids)
    seed = _derive_seed(seed_int, "tie", rfq_id, *sorted_ids)
    return random.Random(seed).choice(sorted_ids)
