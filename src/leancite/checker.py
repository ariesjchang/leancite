"""One claim, start to finish: search for its records, read them, and let the rules in verdict.py decide.

The search and the reader are functions the caller passes in, so the whole path runs in tests without a network."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from . import parsing, prompts, web
from .model import Answer
from .verdict import Part, Result, SourceReading, combine, host, part_results, settled
from .web import Page

MAX_READS = 3                             # one more when the claim has several parts
CITED_FIRST = 2
REDIRECT_HOSTS = ("vertexaisearch.cloud.google.com",)


@dataclass(frozen=True)
class Claim:
    text: str
    as_of: str | None = None
    origin: str | None = None
    cited: tuple[str, ...] = ()           # links the claim's own source gave


Search = Callable[[str], Answer]
Read = Callable[[str, Page], Answer]


def check(claim: Claim, search: Search, read: Read, fetch: Callable[[str], Page | None],
          allow: Callable[[str], tuple[bool, str]] = lambda url: (True, "allowed"), *,
          blocked_hosts: tuple[str, ...] = (), avoid: tuple[str, ...] = (), second_search: bool = False) -> Result:
    """second_search: search once more when proposed pages could not be opened. It changes the cost, so an experiment
    that compares search settings must hold it the same in each."""
    calls: list[tuple[str, Answer]] = []
    terms = [claim.text]                  # what to look for in a page too long to read whole
    ctx = {"text": claim.text, "as_of": claim.as_of or "-", "origin": claim.origin or "-"}

    def ask(prompt: str) -> dict:
        a = search(prompt)
        calls.append(("search", a))
        return parsing.obj(a.text)

    def read_all(todo: list[SourceReading], done: list[SourceReading], parts: list[Part], limit: int) -> None:
        listing = "\n".join(f"{i}. {p.text}{'' if p.core else ' (detail)'}" for i, p in enumerate(parts))
        for s in todo:
            if sum(d.page_read for d in done) >= limit or settled(done, parts):
                return
            if any(d.url == s.url for d in done):
                continue
            if s.skipped:
                done.append(s)
                continue
            if parsing.under(s.url, blocked_hosts):
                done.append(replace(s, skipped="blocked host"))
                continue
            ok, why = allow(s.url)
            if not ok:
                done.append(replace(s, skipped=why))
                continue
            page = fetch(s.url)
            if page is None:
                done.append(replace(s, skipped="page could not be fetched"))
                continue
            text = web.as_text(page)
            if not text.strip():
                done.append(replace(s, skipped="page held no readable text; it may need JavaScript"))
                continue
            page = Page("text/plain", web.excerpt(text, [*terms, *(p.text for p in parts)]))
            a = read(prompts.READ.format(url=s.url, parts=listing, words=prompts.QUOTE_WORDS, **ctx), page)
            calls.append(("read", a))
            done.append(parsing.reading(a.text, s, len(parts), "fetched"))

    def join(done: list[SourceReading], parts: list[Part]) -> list[SourceReading]:
        """Parts that no page settled, decided by comparing the figures that two or more pages gave for them."""
        gave = {(r.index, s.url): (s, p.facts) for r in part_results(done, parts) if r.verdict is None
                for s in done for p in s.parts if p.index == r.index and p.facts}
        pages: dict[int, list[SourceReading]] = {}
        for (i, _), (s, _) in gave.items():
            pages.setdefault(i, []).append(s)
        pages = {i: ss for i, ss in pages.items() if len(ss) > 1}
        if not pages:
            return []
        listing = "\n".join(f"{i}. {parts[i].text}" for i in pages)
        facts = "\n\n".join(f"For part {i}, from {s.url}:\n" + "\n".join(f"- {f}" for f in gave[i, s.url][1])
                            for i, ss in pages.items() for s in ss)
        a = read(prompts.JOIN.format(parts=listing, **ctx), Page("text/plain", facts))
        calls.append(("read", a))
        return parsing.joined(a.text, pages)

    def finish(r: Result) -> Result:
        return replace(r, calls=tuple(calls))

    # The claim's own links come first. An official record there that states all of it is the answer, with no search.
    # Anything weaker goes on to the search, so a link never lowers the standard.
    first: list[SourceReading] = []
    own = parsing.candidates({"candidates": [{"url": u} for u in claim.cited]}, REDIRECT_HOSTS)[:CITED_FIRST]
    if own:
        whole = [Part(claim.text)]
        read_all(own, first, whole, len(own))
        got = part_results(first, whole)[0]
        if got.verdict == "confirmed" and got.official:
            return finish(combine(whole, first))

    prompt = prompts.LOOKUP.format(cited=", ".join(s.url for s in own) or "-",
                                   avoid=prompts.AVOID.format(hosts=", ".join(avoid)) if avoid else "", **ctx)
    found = ask(prompt)
    if not found:
        return finish(Result("not_found", reason="the search answer could not be read"))
    if found.get("checkable") is False:
        return finish(Result("not_checkable", reason=str(found.get("why_not") or "")[:300] or None))
    parts = parsing.parts(found, claim.text)
    terms += parsing.look_for(found)
    limit = MAX_READS + (len(parts) > 1)
    done = [s for s in first if s.access_failed]
    read_all(parsing.candidates(found, REDIRECT_HOSTS), done, parts, limit)
    failed = sorted({host(s.url) for s in done if s.access_failed})
    if second_search and failed and not settled(done, parts):
        again = parsing.candidates(ask(prompt + prompts.RETRY.format(hosts=", ".join(failed))), REDIRECT_HOSTS)
        read_all([s for s in again if host(s.url) not in failed], done, parts, limit)
    return finish(replace(combine(parts, done + join(done, parts)), sources=tuple(done)))
