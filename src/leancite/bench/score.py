"""Scoring. The rules below were fixed before any public run.

The measure that matters most is the false confirmation: a refuted claim that a setup calls supported. A claim that a
setup never answered counts as unsettled and stays in every denominator."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from math import comb, sqrt

from .data import SETS, Item

MEANS = {"confirmed": "supported", "core_confirmed": "supported", "differs": "refuted", "contradicted": "refuted",
         "not_checkable": "unverifiable", "supported": "supported", "refuted": "refuted",
         "unverifiable": "unverifiable"}       # everything else is unsettled

DEEP_MAX_FALSE_CONFIRMATIONS = 0.10
MIN_SAVING = Decimal("0.20")
MAX_ADDED_FALSE_CONFIRMATIONS = 1


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """A 95% interval for a share."""
    if not n:
        return 0.0, 1.0
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def mcnemar(only_a: int, only_b: int) -> float:
    """Exact two-sided chance of a split at least this uneven, among the claims where two setups disagree."""
    n = only_a + only_b
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2**n) if n else 1.0


@dataclass(frozen=True)
class Score:
    arm: str
    claims: int
    refuted: int
    false_confirmations: frozenset[str]
    right: int
    wrong: int
    unsettled: int
    cost_usd: Decimal
    cost_is_measured: bool
    unsure_usd: Decimal = Decimal(0)      # the part of the cost that may not have been billed

    @property
    def false_confirmation_share(self) -> float:
        return len(self.false_confirmations) / self.refuted if self.refuted else 0.0

    @property
    def cost_per_right_usd(self) -> Decimal | None:
        return self.cost_usd / self.right if self.right else None


def _unsure(rows: list[dict]) -> Decimal:
    return sum((Decimal(r.get("unsure_usd", "0")) for r in rows), Decimal(0))


def score(items: list[Item], rows: list[dict], arm: str) -> Score:
    mine = {r["id"]: r for r in rows if r["arm"] == arm}
    said = {i.id: MEANS.get(mine[i.id]["verdict"]) if i.id in mine else None for i in items}
    refuted = [i for i in items if i.label == "refuted"]
    right = sum(said[i.id] == i.label for i in items)
    unsettled = sum(said[i.id] is None for i in items)
    used = [mine[i.id] for i in items if i.id in mine]
    return Score(arm, len(items), len(refuted), frozenset(i.id for i in refuted if said[i.id] == "supported"), right,
                 len(items) - right - unsettled, unsettled, sum((Decimal(r["cost_usd"]) for r in used), Decimal(0)),
                 len(used) == len(items) and all(r["cost_is_measured"] for r in used), _unsure(used))


def cascade(rows: list[dict], cheap: str, deep: str, keep: tuple[str, ...], name: str) -> list[dict]:
    """What "cheap first, deep if needed" would have done, from saved results. A cheap answer in `keep` stands and
    costs the cheap check; any other also pays for the deep one."""
    a, b = ({r["id"]: r for r in rows if r["arm"] == arm} for arm in (cheap, deep))
    out = []
    for i in a.keys() & b.keys():
        if MEANS.get(a[i]["verdict"]) in keep:
            out.append(a[i] | {"arm": name})
        else:
            out.append(b[i] | {"arm": name, "cost_usd": str(Decimal(a[i]["cost_usd"]) + Decimal(b[i]["cost_usd"])),
                               "unsure_usd": str(_unsure([a[i], b[i]])),
                               "cost_is_measured": a[i]["cost_is_measured"] and b[i]["cost_is_measured"]})
    return out


def deep_is_reliable(deep: Score) -> bool:
    return deep.refuted > 0 and deep.false_confirmation_share < DEEP_MAX_FALSE_CONFIRMATIONS


def judge(cheaper: Score, deep: Score) -> tuple[bool | None, str]:
    """Whether a cheaper setup is safe. None: the question cannot be answered from this run."""
    if not deep_is_reliable(deep):
        return None, "the deep check confirms too many wrong claims to be the yardstick"
    added = len(cheaper.false_confirmations - deep.false_confirmations)
    if added > MAX_ADDED_FALSE_CONFIRMATIONS:
        return False, f"{added} wrong claims confirmed that the deep check does not confirm"
    if not (cheaper.cost_is_measured and deep.cost_is_measured):
        return None, "part of the cost is assumed, not measured, so no saving can be claimed"
    low = deep.cost_usd - deep.unsure_usd      # what is unsure counts against the saving
    saving = 1 - cheaper.cost_usd / low if low else Decimal(0)
    if saving < MIN_SAVING:
        return False, f"saves {saving:.0%}, under the {MIN_SAVING:.0%} asked for"
    return True, f"saves {saving:.0%} and adds {added} false confirmation(s)"


def note(s: Score) -> str:
    if not s.cost_is_measured:
        return " (part assumed)"
    return f" (${s.unsure_usd:.2f} of it unsure)" if s.unsure_usd else ""


def report(items: list[Item], rows: list[dict], title: str, enough: int = 0) -> str:
    """With fewer false claims than `enough`, no setup is called safe or unsafe."""
    names = list(dict.fromkeys(r["arm"] for r in rows))
    out = [title, "", f"{len(items)} claims, {sum(i.label == 'refuted' for i in items)} of them refuted", "",
           "| Setup | False confirmations (95% interval) | Right | Wrong | Unsettled | Cost |",
           "| --- | --- | ---: | ---: | ---: | ---: |"]
    if {"low", "high_a"} <= set(names):
        rows = rows + cascade(rows, "low", "high_a", ("supported", "refuted", "unverifiable"), "low, then high") + \
            cascade(rows, "low", "high_a", ("refuted", "unverifiable"), "low, high confirms")
        names += ["low, then high", "low, high confirms"]
    scores = {n: score(items, rows, n) for n in names}
    for s in scores.values():
        lo, hi = wilson(len(s.false_confirmations), s.refuted)
        out.append(f"| {s.arm} | {len(s.false_confirmations)} of {s.refuted} ({lo:.0%} to {hi:.0%}) | {s.right} | "
                   f"{s.wrong} | {s.unsettled} | ${s.cost_usd:.2f}{note(s)} |")
    deep = scores.get("high_a")
    if deep:
        out.append("")
        for n, s in scores.items():
            if n not in ("high_a", "high_b", "memory"):
                ok, why = judge(s, deep)
                if ok and deep.refuted < enough:
                    ok, why = None, f"{why}, but {deep.refuted} false claim(s) are too few to call it safe"
                out.append(f"- {n}: {'safe' if ok else 'cannot say' if ok is None else 'not safe'}: {why}")
        if "high_b" in scores:
            a, b = deep.false_confirmations, scores["high_b"].false_confirmations
            out.append(f"- noise: the two high runs differ on {len(a ^ b)} false confirmation(s), "
                       f"p = {mcnemar(len(a - b), len(b - a)):.2f}")
            said = {(r["arm"], r["id"]): MEANS.get(r["verdict"]) for r in rows}
            apart = sum(said.get(("high_a", i.id)) != said.get(("high_b", i.id)) for i in items)
            out.append(f"- noise: they give a different kind of answer on {apart} of {len(items)} claims")
    return "\n".join(out + by_set(items, rows, names)) + "\n"


def by_set(items: list[Item], rows: list[dict], names: list[str]) -> list[str]:
    """The same answers, for the simple and the harder claims apart. An average of the two would hide a difference."""
    if len({i.set for i in items}) < 2:
        return []
    out = []
    for kind in SETS:
        some = [i for i in items if i.set == kind]
        out += ["", f"{kind.capitalize()} claims ({len(some)}, {sum(i.label == 'refuted' for i in some)} refuted)", "",
                "| Setup | False confirmations | Right | Wrong | Unsettled | Cost |",
                "| --- | ---: | ---: | ---: | ---: | ---: |"]
        for s in (score(some, rows, n) for n in names):
            out.append(f"| {s.arm} | {len(s.false_confirmations)} of {s.refuted} | {s.right} | {s.wrong} | "
                       f"{s.unsettled} | ${s.cost_usd:.2f} |")
    return out
