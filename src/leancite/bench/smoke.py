"""The smoke test: six development claims, at low and at high effort, with each provider.

It shows whether a provider works, whether its costs can be measured, and what the full run would cost. Six claims
cannot show which provider is more accurate. The rule in `choose` was fixed before any paid call."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .data import Item
from .run import Arm
from .score import MEANS

ARMS = (Arm("low", "low"), Arm("high", "high"))
# In this order, so that a run stopped by its limit still has a mix: false and true, English and Korean, four sources.
IDS = ("pc-d4c2a5f8", "pc-7fba6dd9", "pc-f9ef007b", "pc-5ae7837e", "pc-8eac7abb", "pc-b3f380fb")
LIMIT_USD = Decimal("2.50")               # for each provider
LEFT_USD = Decimal(195)                   # of the US$200, once the smoke test's US$5 is gone
MIN_CLAIMS = 4
FULL_CLAIMS = 164
CLEAR_SAVING = Decimal("0.20")


def pick(items: list[Item]) -> list[Item]:
    by_id = {i.id: i for i in items}
    return [by_id[i] for i in IDS]


@dataclass(frozen=True)
class Smoke:
    provider: str
    claims: int
    cost_usd: Decimal
    forecast_usd: Decimal                 # 164 claims: high twice, medium (put halfway), low; no memory arm
    wrong: int
    false_confirmations: int
    unsettled: int                        # shown, but no part of the rule
    problems: tuple[str, ...]


def summary(provider: str, items: list[Item], rows: list[dict], only: set[str]) -> Smoke:
    label = {i.id: i.label for i in items}
    rows = [r for r in rows if r["id"] in only]
    n = len(only)
    each = {a.name: sum((Decimal(r["cost_usd"]) for r in rows if r["arm"] == a.name), Decimal(0)) / max(n, 1)
            for a in ARMS}
    said = [(label[r["id"]], MEANS.get(r["verdict"])) for r in rows]
    forecast = FULL_CLAIMS * (2 * each["high"] + each["low"] + (each["high"] + each["low"]) / 2)
    cut = sum(not r["complete"] for r in rows)
    checks = (
        (n < MIN_CLAIMS, f"only {n} claims finished with both providers, {MIN_CLAIMS} needed"),
        (any(not r["cost_is_measured"] for r in rows), "part of the cost is assumed, not measured"),
        (cut > 1, f"{cut} checks had an answer cut short or declined"),
        (forecast > LEFT_USD, f"the full run would cost about US${forecast:.0f}, more than the US${LEFT_USD} left"))
    return Smoke(provider, n, sum(each.values(), Decimal(0)) * n, forecast,
                 sum(s is not None and s != t for t, s in said),
                 sum(t == "refuted" and s == "supported" for t, s in said),
                 sum(s is None for _, s in said), tuple(why for bad, why in checks if bad))


def finished(rows: list[dict]) -> set[str]:
    """The claims that have both efforts."""
    got = {(r["id"], r["arm"]) for r in rows}
    return {i for i, _ in got if all((i, a.name) in got for a in ARMS)}


def choose(a: Smoke, b: Smoke) -> tuple[str | None, str]:
    """The provider for the full run, or None when a person must decide."""
    fit = [s for s in (a, b) if not s.problems]
    if not fit:
        return None, "neither provider passed"
    if len(fit) == 1:
        return fit[0].provider, "the other provider did not pass"
    cheap, dear = sorted(fit, key=lambda s: s.forecast_usd)
    if cheap.false_confirmations > dear.false_confirmations + 1:
        return None, f"{cheap.provider} is cheaper but confirmed more false claims"
    if cheap.forecast_usd <= dear.forecast_usd * (1 - CLEAR_SAVING):
        return cheap.provider, f"cheaper by {1 - cheap.forecast_usd / dear.forecast_usd:.0%}"
    if cheap.wrong != dear.wrong:
        return min(fit, key=lambda s: s.wrong).provider, "costs are close, and it gave fewer wrong answers"
    return None, "costs and wrong answers are too close to call"


def report(items: list[Item], runs: dict[str, list[dict]]) -> str:
    both = set.intersection(*(finished(r) for r in runs.values()))
    got = [summary(name, items, rows, both) for name, rows in runs.items()]
    out = ["| Provider | Claims | Cost | Full-run forecast | Wrong | False claims confirmed | Unsettled | Problems |",
           "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |"]
    out += [f"| {s.provider} | {s.claims} | US${s.cost_usd:.2f} | US${s.forecast_usd:.0f} | {s.wrong} | "
            f"{s.false_confirmations} | {s.unsettled} | {'; '.join(s.problems) or 'none'} |" for s in got]
    if len(got) == 2:
        who, why = choose(*got)
        out += ["", f"By the rule set in advance: {who or 'no choice'}. Reason: {why}."]
    return "\n".join([*out, "", "Six claims cannot show which provider is more accurate.", ""])
