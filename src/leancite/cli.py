from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

import httpx

from .bench import data, score
from .bench.run import ARMS, Arm, code, require_frozen, run, setup
from .bench.scripted import Scripted
from .bench.spend import Ledger, LimitReached
from .providers import PROVIDERS, ProviderError

CLAIMS = Path("benchmark/claims.jsonl")
RUNS = Path("runs")
FROZEN = Path("benchmark/frozen.json")
RESULTS = Path("benchmark/results.csv")
PILOT_LIMIT_USD, TEST_LIMIT_USD = Decimal(72), Decimal(100)
REPEAT_LIMIT_USD = Decimal(15)
ENOUGH_REFUTED = 50                       # below this, a clean score still allows a true share of 7% or more
LOW_AGAIN = (Arm("low_b", "low"),)
QUICK = tuple(a for a in ARMS if a.name not in ("high_b", "memory"))


def dry_run(claims: Path, out: Path | None) -> str:
    """Every claim through every setup with made-up answers. No network, no key, no cost."""
    items = data.load(claims)
    provider = Scripted(items)
    with tempfile.TemporaryDirectory() as tmp:
        rows = run(items, ARMS, provider, out or Path(tmp), Decimal(1000), setup(claims, ARMS, provider))
    return score.report(items, rows, "DRY RUN: made-up answers, no model was called. These are not results.")


def results(claims: Path, saved: Path) -> str:
    """The published test run, scored again from its saved answers. No network, no key, no cost."""
    with saved.open(encoding="utf-8", newline="") as f:
        rows = [r | {"cost_is_measured": r["cost_is_measured"] == "True"} for r in csv.DictReader(f)]
    return score.report(data.load(claims, "test"), rows, "TEST RUN, 23 and 24 December 2026. low_b is low, run again.")


def provider_class(name: str) -> type:
    """"openai", "claude", or your own as path/to/file.py:ClassName."""
    if name in PROVIDERS:
        return PROVIDERS[name]
    file, _, cls = name.rpartition(":")
    if not file.endswith(".py") or not Path(file).is_file():
        raise ProviderError(f"{name} is not {', '.join(PROVIDERS)} or an existing path/to/file.py:ClassName")
    spec = importlib.util.spec_from_file_location(Path(file).stem, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not isinstance(getattr(module, cls, None), type):
        raise ProviderError(f"{file} has no class called {cls}")
    return getattr(module, cls)


def plan(name: str, what: str, limit: Decimal) -> str:
    p = provider_class(name)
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
    provider = provider_class(name)()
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


def pilot_run(claims: Path, name: str, runs: Path, quick: bool = False, only: str | None = None) -> str:
    """Each version of the code gets its own folder. The limit is for all pilots together. A quick one leaves out the
    second high run and the memory setup. `only` takes one set of claims."""
    items, arms = data.load(claims, "dev", only), QUICK if quick else ARMS
    out = runs / f"pilot-{name}-{code()[:8]}{f'-{only}' if only else ''}{'-quick' if quick else ''}"
    before = sum((Ledger(f, Decimal(0)).committed for f in runs.glob("pilot-*/calls.jsonl") if f.parent != out),
                 Decimal(0))
    note = paid_run(claims, items, arms, name, out, PILOT_LIMIT_USD - before)
    return note + pilot_report(claims, items, arms, _rows(out), only)


def compare_run(claims: Path, items: list[data.Item], name: str, runs: Path, quick: bool, limit: Decimal) -> str:
    """PAID. Any provider on any labelled claims. The limit is for this comparison; a higher one carries it on."""
    arms = QUICK if quick else ARMS
    spec = setup(claims, arms, provider_class(name)("no key needed to name the setup"))
    out = runs / f"compare-{hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12]}"
    note = paid_run(claims, items, arms, name, out, limit)
    rows = _rows(out)
    got = {(r["id"], r["arm"]) for r in rows}
    whole = [i for i in items if all((i.id, a.name) in got for a in arms)]
    if not whole:
        return note + "No claim has finished in every setup yet.\n"
    ids = {i.id for i in whole}
    title = f"{spec['provider']}: the {len(whole)} of {len(items)} claims that finished in every setup"
    text = score.report(whole, [r for r in rows if r["id"] in ids], title, ENOUGH_REFUTED)
    return f"{note}{text}\nEvery answer is in {out}.\n"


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


def _rows(out: Path) -> list[dict]:
    f = out / "results.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


PLANS = {"pilot": ("The development claims in all five setups, counting earlier pilots", PILOT_LIMIT_USD),
         "quick": ("The development claims at high, medium and low, counting earlier pilots", PILOT_LIMIT_USD),
         "test": ("The 162 test claims in all five setups, once", TEST_LIMIT_USD),
         "again": ("The 162 test claims at low effort, a second time", REPEAT_LIMIT_USD)}


def main() -> None:
    ap = argparse.ArgumentParser(prog="leancite")
    ap.add_argument("--claims", type=Path, default=CLAIMS)
    sub = ap.add_subparsers(dest="command", required=True)
    d = sub.add_parser("dry-run", help="exercise the whole benchmark with made-up answers, offline")
    d.add_argument("--out", type=Path, help="keep the run's files here")
    sub.add_parser("results", help="score the published test run again from its saved answers, offline")
    c = sub.add_parser("compare", help="low, medium and high effort with your own model, on these claims or your own")
    c.add_argument("what", metavar="PROVIDER", help="openai, claude, or path/to/file.py:ClassName")
    c.add_argument("--claims", type=Path, default=argparse.SUPPRESS, help="your own labelled claims, one JSON a line")
    c.add_argument("--split", choices=("dev", "test"), help="only this part of the claims")
    c.add_argument("--limit", type=Decimal, default=Decimal(5), help="US$ to stop at (default 5)")
    c.add_argument("--quick", action="store_true", help="leave out the second high run and the memory setup")
    t = sub.add_parser("pilot", help="this benchmark's own test, step 1: every setup on the development claims")
    t.add_argument("what", choices=tuple(PROVIDERS))
    t.add_argument("--quick", action="store_true", help="only one high run, medium and low")
    t.add_argument("--set", choices=data.SETS, dest="only", help="only this set of claims")
    z = sub.add_parser("freeze", help="step 2: record the setup that the test run must match")
    z.add_argument("what", choices=tuple(PROVIDERS))
    z.add_argument("--runs", type=Path, default=RUNS)
    e = sub.add_parser("test", help="step 3: the frozen setup on the test claims, once")
    e.add_argument("what", choices=tuple(PROVIDERS))
    e.add_argument("--low-again", action="store_true", help="after a finished test run that low passed: low once more")
    for x in (c, t, e):
        x.add_argument("--spend", action="store_true", help="make the paid calls; without it, only the plan is shown")
        x.add_argument("--runs", type=Path, default=RUNS)
    a = ap.parse_args()
    if not a.claims.exists():
        ap.error(f"{a.claims} not found; run this from the repository root")
    try:
        if a.command == "dry-run":
            text = dry_run(a.claims, a.out)
        elif a.command == "results":
            text = results(a.claims, RESULTS)
        elif a.command == "freeze":
            text = freeze(a.claims, a.what, a.runs, FROZEN)
        elif a.command == "compare":
            items = sorted(data.load(a.claims, a.split), key=lambda i: hashlib.sha256(i.id.encode()).digest())
            what = f"{len(items)} claims at high, medium and low{'' if a.quick else ', high again, and from memory'}"
            text = compare_run(a.claims, items, a.what, a.runs, a.quick, a.limit) if a.spend else \
                plan(a.what, f"{what}, in a mixed order", a.limit)
        elif not a.spend:
            kind = "quick" if getattr(a, "quick", False) else "again" if getattr(a, "low_again", False) else a.command
            text = plan(a.what, *PLANS[kind])
        elif a.command == "pilot":
            text = pilot_run(a.claims, a.what, a.runs, a.quick, a.only)
        else:
            text = (repeat_run if a.low_again else test_run)(a.claims, a.what, a.runs, FROZEN)
    except (ProviderError, ValueError, httpx.HTTPError) as e:
        ap.exit(1, f"{type(e).__name__}: {e}\nFinished claims are saved; the same command carries on from there.\n")
    print(text, end="")
