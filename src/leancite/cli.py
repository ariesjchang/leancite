from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

import httpx

from .bench import data, score, smoke
from .bench.run import ARMS, Arm, code, require_frozen, run, setup
from .bench.scripted import Scripted
from .bench.spend import Ledger, LimitReached
from .providers import PROVIDERS, ProviderError

CLAIMS = Path("benchmark/claims.jsonl")
RUNS = Path("runs")
FROZEN = Path("benchmark/frozen.json")
PILOT_LIMIT_USD, TEST_LIMIT_USD = Decimal(72), Decimal(100)
REPEAT_LIMIT_USD = Decimal(15)
LOW_AGAIN = (Arm("low_b", "low"),)
QUICK = tuple(a for a in ARMS if a.name not in ("high_b", "memory"))


def dry_run(claims: Path, out: Path | None) -> str:
    """Every claim through every setup with made-up answers. No network, no key, no cost."""
    items = data.load(claims)
    provider = Scripted(items)
    with tempfile.TemporaryDirectory() as tmp:
        rows = run(items, ARMS, provider, out or Path(tmp), Decimal(1000), setup(claims, ARMS, provider))
    return score.report(items, rows, "DRY RUN: made-up answers, no model was called. These are not results.")


def plan(name: str, what: str, limit: Decimal) -> str:
    p = PROVIDERS[name]
    contact = os.environ.get("LEANCITE_CONTACT")
    asks = "NOT SET. SEC.gov asks automated readers for a contact address"
    return "\n".join((
        f"Provider: {p.vendor}, model {p.model}",
        f"{what}, with a limit of US${limit}.",
        "Each call reserves an estimate first. If one costs more than that, the run stops there, possibly just over.",
        f"{p.key_name}: {'set' if os.environ.get(p.key_name) else 'NOT SET'}",
        f"LEANCITE_CONTACT: {'set' if contact else asks}",
        "Nothing was spent. Add --spend to run it.", ""))


def paid_run(claims: Path, items: list[data.Item], arms: tuple[Arm, ...], name: str, out: Path, limit: Decimal) -> str:
    """PAID. Runs, or carries on with, one provider. Returns a note if the limit stopped it."""
    provider = PROVIDERS[name]()
    total, done = len(items) * len(arms), len(_rows(out))

    def show(row: dict) -> None:
        nonlocal done
        done += 1
        print(f"{done}/{total} {row['id']} {row['arm']}: {row['verdict']}, US${Decimal(row['cost_usd']):.3f}",
              file=sys.stderr, flush=True)

    try:
        run(items, arms, provider, out, limit, setup(claims, arms, provider), show)
    except LimitReached as e:
        return f"Stopped: {e}\n\n"
    return ""


def smoke_run(claims: Path, name: str, runs: Path) -> str:
    items, out = smoke.pick(data.load(claims, "dev")), runs / f"smoke-{name}"
    note = paid_run(claims, items, smoke.ARMS, name, out, smoke.LIMIT_USD)
    return note + smoke.report(items, {name: _rows(out)})


def pilot_run(claims: Path, name: str, runs: Path, quick: bool = False, only: str | None = None) -> str:
    """Each version of the code gets its own folder. The limit is for all pilots together. A quick one leaves out the
    second high run and the memory setup. `only` takes one set of claims."""
    items, arms = data.load(claims, "dev", only), QUICK if quick else ARMS
    out = runs / f"pilot-{name}-{code()[:8]}{f'-{only}' if only else ''}{'-quick' if quick else ''}"
    before = sum((Ledger(f, Decimal(0)).committed for f in runs.glob("pilot-*/calls.jsonl") if f.parent != out),
                 Decimal(0))
    note = paid_run(claims, items, arms, name, out, PILOT_LIMIT_USD - before)
    return note + pilot_report(claims, items, arms, _rows(out), only)


def finished(items: list[data.Item], arms: tuple[Arm, ...], rows: list[dict]) -> int:
    got = {(r["id"], r["arm"]) for r in rows}
    return sum(all((i.id, a.name) in got for a in arms) for i in items)


def pilot_report(claims: Path, items: list[data.Item], arms: tuple[Arm, ...], rows: list[dict],
                 only: str | None = None) -> str:
    """The scores, every answer that was not right, and what the test run would cost."""
    label = {i.id: i.label for i in items}
    text = score.report(items, rows, "PILOT on the development claims, to find faults. These are not results.")
    missed = [r for r in rows if r["arm"] != "memory" and score.MEANS.get(r["verdict"]) != label[r["id"]]]
    whole = finished(items, arms, rows)
    out = [text, "Not right (memory left out):", ""]
    out += [f"- {r['id']} {r['arm']}: {r['verdict']}, label {label[r['id']]}{'. ' + r['reason'] if r['reason'] else ''}"
            for r in missed] or ["- none"]
    if whole:
        spent = {a.name: sum((Decimal(r["cost_usd"]) for r in rows if r["arm"] == a.name), Decimal(0)) for a in arms}
        full = sum(spent.values(), Decimal(0)) + (spent["high_a"] if "high_b" not in spent else 0)
        out += ["", f"{whole} of {len(items)} claims finished. At this cost, the test run would come to about "
                    f"US${full / whole * len(data.load(claims, 'test', only)):.0f}"
                    f"{f' for the {only} claims' if only else ''}."]
    return "\n".join([*out, ""])


def freeze(claims: Path, name: str, runs: Path, frozen: Path) -> str:
    """Records the setup that the test run must match. Pilots of exactly this code must have taken every development
    claim through high, medium and low. They may be several, one for each set of claims."""
    if (runs / f"test-{name}").exists():
        raise ProviderError("the test run has begun, so its setup can no longer change")
    items = data.load(claims, "dev")
    done = sorted(runs.glob(f"pilot-{name}-{code()[:8]}*"))
    left = len(items) - finished(items, QUICK, [r for d in done for r in _rows(d)])
    if left:
        raise ProviderError(f"{left} development claims have no finished pilot with this version of the code")
    frozen.write_text(json.dumps(_spec(claims, name), indent=2) + "\n", encoding="utf-8")
    strength = ", ".join(str(d) for d in done)
    return f"Frozen in {frozen}, on the strength of {strength}. Commit and tag it before the test run.\n"


def _spec(claims: Path, name: str) -> dict:
    p = PROVIDERS[name]
    return setup(claims, ARMS, p("no key needed to name the setup"))


def test_run(claims: Path, name: str, runs: Path, frozen: Path) -> str:
    """PAID, and once only: the frozen setup on the test claims."""
    require_frozen(frozen, _spec(claims, name))
    items, out = data.load(claims, "test"), runs / f"test-{name}"
    note = paid_run(claims, items, ARMS, name, out, TEST_LIMIT_USD)
    whole = finished(items, ARMS, _rows(out))
    title = "TEST RUN" if whole == len(items) else f"TEST RUN, UNFINISHED: {whole} of {len(items)} claims. Not results."
    return note + score.report(items, _rows(out), title)


def repeat_run(claims: Path, name: str, runs: Path, frozen: Path) -> str:
    """PAID. The low setup once more on the test claims, under the same frozen setup. Set in advance: it runs only
    after a finished test run in which low passed, and low is called safe only if both runs pass."""
    require_frozen(frozen, _spec(claims, name))
    items, first = data.load(claims, "test"), _rows(runs / f"test-{name}")
    if finished(items, ARMS, first) < len(items):
        raise ProviderError("the test run is not finished")
    if score.judge(score.score(items, first, "low"), score.score(items, first, "high_a"))[0] is not True:
        raise ProviderError("low did not pass in the test run, so there is nothing to repeat")
    out = runs / f"test-{name}-low-again"
    note = paid_run(claims, items, LOW_AGAIN, name, out, REPEAT_LIMIT_USD)
    again = _rows(out)
    whole = finished(items, LOW_AGAIN, again)
    title = "LOW, RUN AGAIN" if whole == len(items) else f"LOW, RUN AGAIN, UNFINISHED: {whole} of {len(items)} claims"
    return note + score.report(items, [r for r in first if r["arm"] in ("high_a", "low")] + again, title)


def smoke_compare(claims: Path, runs: Path) -> str:
    return smoke.report(data.load(claims, "dev"), {n: _rows(runs / f"smoke-{n}") for n in PROVIDERS})


def _rows(out: Path) -> list[dict]:
    f = out / "results.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


PLANS = {"smoke": (f"Up to {len(smoke.IDS)} claims at low and high effort", smoke.LIMIT_USD),
         "pilot": ("The development claims in all five setups, counting earlier pilots", PILOT_LIMIT_USD),
         "quick": ("The development claims at high, medium and low, counting earlier pilots", PILOT_LIMIT_USD),
         "test": ("The 162 test claims in all five setups, once", TEST_LIMIT_USD),
         "again": ("The 162 test claims at low effort, a second time", REPEAT_LIMIT_USD)}


def main() -> None:
    ap = argparse.ArgumentParser(prog="leancite")
    ap.add_argument("--claims", type=Path, default=CLAIMS)
    sub = ap.add_subparsers(dest="command", required=True)
    d = sub.add_parser("dry-run", help="exercise the whole benchmark with made-up answers, offline")
    d.add_argument("--out", type=Path, help="keep the run's files here")
    s = sub.add_parser("smoke", help="try a live provider on six claims, or compare the two")
    s.add_argument("what", choices=(*PROVIDERS, "compare"))
    t = sub.add_parser("pilot", help="every setup on the development claims, with one live provider")
    t.add_argument("what", choices=tuple(PROVIDERS))
    t.add_argument("--quick", action="store_true", help="only one high run, medium and low")
    t.add_argument("--set", choices=data.SETS, dest="only", help="only this set of claims")
    z = sub.add_parser("freeze", help="record the setup that the test run must match")
    z.add_argument("what", choices=tuple(PROVIDERS))
    z.add_argument("--runs", type=Path, default=RUNS)
    e = sub.add_parser("test", help="the frozen setup on the test claims, once")
    e.add_argument("what", choices=tuple(PROVIDERS))
    e.add_argument("--low-again", action="store_true", help="after a finished test run that low passed: low once more")
    for x in (s, t, e):
        x.add_argument("--spend", action="store_true", help="make the paid calls; without it, only the plan is shown")
        x.add_argument("--runs", type=Path, default=RUNS)
    a = ap.parse_args()
    if not a.claims.exists():
        ap.error(f"{a.claims} not found; run this from the repository root")
    try:
        if a.command == "dry-run":
            text = dry_run(a.claims, a.out)
        elif a.what == "compare":
            text = smoke_compare(a.claims, a.runs)
        elif a.command == "freeze":
            text = freeze(a.claims, a.what, a.runs, FROZEN)
        elif not a.spend:
            kind = "quick" if getattr(a, "quick", False) else "again" if getattr(a, "low_again", False) else a.command
            text = plan(a.what, *PLANS[kind])
        elif a.command == "smoke":
            text = smoke_run(a.claims, a.what, a.runs)
        elif a.command == "pilot":
            text = pilot_run(a.claims, a.what, a.runs, a.quick, a.only)
        else:
            text = (repeat_run if a.low_again else test_run)(a.claims, a.what, a.runs, FROZEN)
    except (ProviderError, ValueError, httpx.HTTPError) as e:
        ap.exit(1, f"{type(e).__name__}: {e}\nFinished claims are saved; the same command carries on from there.\n")
    print(text, end="")
