"""Run one or more setups ("arms") over a split, saving each claim as it finishes, so a crash repeats at most one."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from typing import Protocol

from .. import __version__, parsing, prompts
from ..checker import Claim, check
from ..model import Answer
from ..web import Page
from .data import Item, fingerprint
from .spend import Ledger


@dataclass(frozen=True)
class Arm:
    name: str
    effort: str                           # the search effort, exactly as the provider names it
    memory_only: bool = False


# The high setting runs twice: how often it disagrees with itself is the noise every other comparison is read against.
ARMS = (Arm("high_a", "high"), Arm("high_b", "high"), Arm("medium", "medium"), Arm("low", "low"),
        Arm("memory", "high", memory_only=True))


class Provider(Protocol):
    """What a live or scripted provider offers. The live ones are in providers.py."""
    name: str

    def search(self, prompt: str, effort: str) -> Answer: ...
    def read(self, prompt: str, page: Page) -> Answer: ...
    def recall(self, prompt: str, effort: str) -> Answer: ...
    def worst_case(self, step: str, effort: str) -> Decimal: ...
    def fetch(self, url: str) -> Page | None: ...
    def allow(self, url: str) -> tuple[bool, str]: ...


def code() -> str:
    """A hash of the source that decides what a run does. Scoring and the command line are left out."""
    root = Path(__file__).parents[1]
    names = ("model", "verdict", "prompts", "parsing", "web", "checker", "providers", "bench/run")
    return hashlib.sha256(b"\0".join((root / f"{n}.py").read_bytes() for n in names)).hexdigest()[:16]


def setup(claims_path: Path, arms: tuple[Arm, ...], provider: Provider) -> dict:
    """Everything that must not change between the pilot and the test run."""
    return {"package": __version__, "code": code(), "prompts": prompts.fingerprint(),
            "claims": fingerprint(claims_path), "provider": provider.name, "arms": [asdict(a) for a in arms],
            "second_search": False}


def _judge(item: Item, arm: Arm, provider: Provider, ledger: Ledger) -> dict:
    """One claim under one arm. The provider is shown the text and the date, never the label, trap or record."""
    calls: list[tuple[str, Answer]] = []

    def paid(step: str, make: Callable[[], Answer]) -> Answer:
        a = ledger.call(f"{arm.name}:{item.id}:{step}", provider.worst_case(step, arm.effort), make)
        calls.append((step, a))
        return a

    sources, parts = [], []               # each page proposed and what became of it; what decided each part
    if arm.memory_only:
        a = paid("recall", lambda: provider.recall(prompts.MEMORY.format(text=item.text, as_of=item.as_of), arm.effort))
        verdict, reason, url = str(parsing.obj(a.text).get("verdict") or "unknown"), None, None
    else:
        r = check(Claim(item.text, item.as_of), lambda p: paid("search", lambda: provider.search(p, arm.effort)),
                  lambda p, page: paid("read", lambda: provider.read(p, page)), provider.fetch, provider.allow)
        verdict, reason, url = r.verdict, r.reason, r.url
        sources = [{"url": s.url, "outcome": s.skipped or ("read" if s.page_read else "unreadable"),
                    "facts": [f for p in s.parts for f in p.facts]} for s in r.sources]
        parts = [{"text": p.part.text, "core": p.part.core, "verdict": p.verdict, "official": p.official, "url": p.url,
                  "also": p.also, "missing": p.missing, "differs": p.differs, "note": p.note, "conflict": p.conflict}
                 for p in r.parts]
    answers = [a for _, a in calls]
    searched = [a for s, a in calls if s == "search"]
    return {"id": item.id, "arm": arm.name, "verdict": verdict, "reason": reason, "url": url,
            "sources": sources, "parts": parts,
            "cost_usd": str(sum((a.cost_usd for a in answers), Decimal(0))),
            "unsure_usd": str(sum((a.unsure_usd for a in answers), Decimal(0))),
            "cost_is_measured": all(a.cost_is_measured and a.searches is not None for a in answers),
            "searches": None if any(a.searches is None for a in searched) else sum(a.searches for a in searched),
            "complete": all(a.complete for a in answers),
            "models": sorted({a.model for a in answers if a.model})}


def run(items: list[Item], arms: tuple[Arm, ...], provider: Provider, out: Path, limit_usd: Decimal,
        spec: dict, on_row: Callable[[dict], None] = lambda row: None) -> list[dict]:
    """Results for every claim and arm. A second call with the same `out` carries on where the first stopped, and
    refuses if the setup has changed since."""
    out.mkdir(parents=True, exist_ok=True)
    spec_file, results = out / "setup.json", out / "results.jsonl"
    if spec_file.exists():
        if json.loads(spec_file.read_text(encoding="utf-8")) != spec:
            raise ValueError(f"{out} holds a run with another setup; use a new folder")
    else:
        spec_file.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    rows = [json.loads(x) for x in results.read_text(encoding="utf-8").splitlines()] if results.exists() else []
    done = {(r["arm"], r["id"]) for r in rows}
    ledger = Ledger(out / "calls.jsonl", limit_usd)
    with results.open("a", encoding="utf-8") as f:
        for item in items:                # claim by claim, so an early stop leaves every arm with the same claims
            for arm in arms:
                if (arm.name, item.id) in done:
                    continue
                row = _judge(item, arm, provider, ledger)
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                rows.append(row)
                on_row(row)
    return rows


def require_frozen(frozen: Path, spec: dict) -> None:
    """The test split runs only on a setup that was frozen after the pilot."""
    if not frozen.exists() or json.loads(frozen.read_text(encoding="utf-8")) != spec:
        raise ValueError("the test split needs a frozen setup that matches this one exactly")
