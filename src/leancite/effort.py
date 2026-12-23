"""Which search effort a claim gets by its priority: 0 is the most urgent."""

from __future__ import annotations

from typing import Literal

Effort = Literal["low", "medium", "high"]


def for_priority(priority: int | None) -> Effort:
    """High for priorities 0 to 3, low after that and for a claim with none.

    0 is a real priority. The first version of this rule read `priority or 5`, which sent the most urgent claims to the
    cheapest search for at least two weeks, with no error to show for it."""
    return "low" if priority is None or priority > 3 else "high"
