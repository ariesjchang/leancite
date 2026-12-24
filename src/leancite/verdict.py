"""From page readings to a verdict. No model, no network: every rule here is ordinary code with a test.

A claim is split into parts. A part is core (what the claim is about) or a detail (an exact date, a count).

Claim verdicts
  confirmed       every part is stated by a page
  core_confirmed  the core parts are stated; a detail, or an element of a part, was not found
  incomplete      some parts are stated, and a core part was found nowhere
  differs         a page reports the same thing with another figure, date, scope or actor, or pages of equal rank
                  disagree
  contradicted    a page states that a core part did not happen or is not so
  not_found       no page that could be read speaks to the claim
  not_checkable   there is no record to compare it with: a forecast, an opinion, the speaker's own estimate
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

Basis = Literal["official_record", "company_statement", "media_report", "history"]
BASES = ("official_record", "company_statement", "media_report", "history")
VERDICTS = ("confirmed", "core_confirmed", "incomplete", "differs", "contradicted", "not_found", "not_checkable")
DECISIVE = ("confirmed", "differs", "contradicted")
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
DATES = re.compile(rf"\d{{4}}-\d\d-\d\d|\d+\s*[년월일]|{_MONTH}\s+\d{{1,2}}(?![\d.,]*\d)|"
                   rf"\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}|(?<![\d.,])(?:19|20)\d\d(?![\d.,]*\d)")
NUMBER = re.compile(r"(?<![\w.])(?<!\w-)\d[\d,]*+(?:\.\d+)?+(?!-[A-Z])")     # but not in a name: 10-K, Q3, COVID-19


@dataclass(frozen=True)
class Part:
    text: str
    core: bool = True
    basis: Basis = "official_record"


@dataclass(frozen=True)
class PartReading:
    """What one page says about one part. `missing` lists elements of a confirmed part that the page leaves out.
    `facts` holds the figures a page gives for a part it cannot settle alone, as when a claim compares two years."""
    index: int
    verdict: Literal["confirmed", "differs", "contradicted", "not_addressed"]
    missing: tuple[str, ...] = ()
    differs: str | None = None
    quote: str | None = None
    note: str | None = None
    facts: tuple[str, ...] = ()


@dataclass(frozen=True)
class SourceReading:
    """One candidate page: read, or skipped with the reason."""
    url: str
    title: str | None = None
    publisher: str | None = None
    official: bool = False
    page_read: bool = False
    skipped: str | None = None
    via: str | None = None
    parts: tuple[PartReading, ...] = ()
    published_on: str | None = None
    later_change: str | None = None
    also: tuple[str, ...] = ()            # the other pages, when figures from several were compared

    @property
    def access_failed(self) -> bool:
        return self.skipped is not None or not self.page_read


@dataclass(frozen=True)
class PartResult:
    index: int
    part: Part
    verdict: Literal["confirmed", "details", "differs", "contradicted"] | None = None
    official: bool = False
    url: str | None = None
    publisher: str | None = None
    quote: str | None = None
    note: str | None = None
    missing: tuple[str, ...] = ()
    differs: str | None = None
    conflict: bool = False
    also: tuple[str, ...] = ()


@dataclass(frozen=True)
class Result:
    verdict: str
    parts: tuple[PartResult, ...] = ()
    sources: tuple[SourceReading, ...] = ()
    url: str | None = None
    official: bool = False
    reason: str | None = None             # why nothing was found, or why the claim is not checkable
    later_change: str | None = None
    calls: tuple = field(default=(), repr=False)


def host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def figures(text: str) -> set[str]:
    """The numbers in a text, leaving out dates and names: a page may well show an amount and not its filing date."""
    return {n.replace(",", "") for n in NUMBER.findall(DATES.sub(" ", text))}


def part_results(sources: list[SourceReading], parts: list[Part]) -> list[PartResult]:
    """The deciding reading for each part.

    - Silence decides nothing: a page that does not address a part is ignored for that part.
    - An official record outranks other pages only where it speaks to the part in full. One that is silent, or that
      states the part incompletely, does not override a report that confirms it.
    - Pages of equal rank that disagree make the part "differs", never a silent choice of one of them.
    - A page confirms no part whose own figure it does not give, whatever the reader called it.
    """
    out = []
    for i, part in enumerate(parts):
        found = []
        for s in sources:
            if not s.page_read:
                continue
            for p in s.parts:
                if p.index == i and p.verdict in DECISIVE:
                    if p.verdict == "confirmed" and figures(part.text) & figures(" ; ".join(p.missing)):
                        continue
                    found.append((s, p, "details" if p.verdict == "confirmed" and p.missing else p.verdict))
        pool = [f for f in found if f[0].official and f[2] != "details"] or found
        kinds = {v for _, _, v in pool}
        conflict = bool(kinds & {"confirmed", "details"}) and bool(kinds & {"differs", "contradicted"})
        order = ("differs", "contradicted") if conflict else ("contradicted", "differs", "confirmed", "details")
        pick = next((f for want in order for f in pool if f[2] == want), None)
        if pick is None:
            out.append(PartResult(i, part))
            continue
        s, p, v = pick
        out.append(PartResult(i, part, "differs" if conflict else v, s.official, s.url, s.publisher, p.quote, p.note,
                              p.missing, p.differs, conflict, s.also))
    return out


def settled(sources: list[SourceReading], parts: list[Part]) -> bool:
    """Whether reading can stop: every part is confirmed in full, by an official record, or by any page when the part
    is a media report or a past event. A disagreement never stops the reading, since it may be the wrong document."""
    return all(r.verdict == "confirmed" and (r.official or r.part.basis in ("media_report", "history"))
               for r in part_results(sources, parts))


def combine(parts: list[Part], sources: list[SourceReading]) -> Result:
    res = part_results(sources, parts)
    core = [r for r in res if r.part.core]
    seen = [r.verdict for r in res]
    if all(v is None for v in seen):
        return Result("not_found", tuple(res), tuple(sources), reason=why_not(sources))
    if any(r.verdict == "contradicted" for r in core):
        verdict = "contradicted"
    elif "differs" in seen or "contradicted" in seen:
        verdict = "differs"
    elif all(v == "confirmed" for v in seen):
        verdict = "confirmed"
    elif all(r.verdict in ("confirmed", "details") for r in core):
        verdict = "core_confirmed"
    else:
        verdict = "incomplete"
    want = {"contradicted": ("contradicted",), "differs": ("differs", "contradicted")}.get(verdict,
                                                                                         ("confirmed", "details"))
    lead = next(r for group in (core, res) for r in group if r.verdict in want)
    return Result(verdict, tuple(res), tuple(sources), lead.url,
                  verdict in ("confirmed", "core_confirmed") and all(r.official for r in core),
                  later_change=next((s.later_change for s in sources if s.later_change), None))


def why_not(sources: list[SourceReading]) -> str:
    """A not_found names its cause: "nothing says so" and "nothing could be opened" are different findings."""
    if not sources:
        return "the search proposed no source"
    n: dict[str, int] = {}
    for s in sources:
        k = s.skipped or ("page could not be read" if not s.page_read else
                          "read, but gives only some of the figures" if any(p.facts for p in s.parts) else
                          "read, and silent on the claim")
        n[k] = n.get(k, 0) + 1
    return f"{len(sources)} candidate(s): " + "; ".join(f"{k} ({c})" for k, c in n.items())
