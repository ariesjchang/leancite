"""What a model call gives back. The checker knows nothing of any provider: it takes functions that return an Answer."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Answer:
    text: str
    cost_usd: Decimal = Decimal(0)
    model: str | None = None              # the model the provider says it served, not the one asked for
    input_tokens: int = 0
    output_tokens: int = 0
    searches: int | None = 0              # None: the call could search, and the provider did not say how often
    cost_is_measured: bool = True         # False when any part of cost_usd is an assumption
    unsure_usd: Decimal = Decimal(0)      # how much of cost_usd may not have been billed
    complete: bool = True                 # False when the provider cut the answer short or declined it
