"""A spending limit that holds across crashes.

Each call reserves its worst case on disk before it is made and records the real cost after. A call that was
interrupted keeps its reservation, because the provider may have billed it. The limit is as good as the worst case
the caller states: if one call costs more than it reserved, the run stops there."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

from ..model import Answer


class LimitReached(RuntimeError):
    pass


class Ledger:
    def __init__(self, path: Path, limit_usd: Decimal):
        self.path, self.limit, self.calls = path, limit_usd, {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                d = json.loads(line)
                self.calls[d["n"]] = Decimal(d["usd"])

    @property
    def committed(self) -> Decimal:
        return sum(self.calls.values(), Decimal(0))

    def _write(self, n: int, state: str, usd: Decimal, **more) -> None:
        self.calls[n] = usd
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"n": n, "state": state, "usd": str(usd), **more}) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def call(self, step: str, worst_usd: Decimal, make: Callable[[], Answer]) -> Answer:
        if worst_usd < 0:
            raise ValueError("a worst case cannot be negative")
        if self.committed + worst_usd > self.limit:
            raise LimitReached(f"US${self.committed:.2f} is committed; {step} could add US${worst_usd:.2f}, over the "
                               f"US${self.limit:.2f} limit")
        n = max(self.calls, default=0) + 1
        self._write(n, "reserved", worst_usd, step=step)
        a = make()
        self._write(n, "settled", a.cost_usd, step=step, model=a.model, input_tokens=a.input_tokens,
                    output_tokens=a.output_tokens, searches=a.searches, cost_is_measured=a.cost_is_measured,
                    unsure_usd=str(a.unsure_usd), complete=a.complete)
        if a.cost_usd > worst_usd:
            raise LimitReached(f"{step} cost US${a.cost_usd:.4f}, more than the US${worst_usd:.4f} it reserved: "
                               "correct the worst case before going on")
        return a
