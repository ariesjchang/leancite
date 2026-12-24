"""Model answers into typed values. Anything malformed becomes the cautious value, never an exception or a verdict."""

from __future__ import annotations

import json
import re
from typing import Any

from .prompts import QUOTE_WORDS
from .verdict import BASES, DECISIVE, Part, PartReading, SourceReading, host

MAX_PARTS, MAX_CANDIDATES = 4, 5
NO_ANSWER = "the reader gave no usable answer"


def obj(text: str) -> dict[str, Any]:
    m = re.search(r"\{.*\}", text or "", re.DOTALL)
    try:
        out = json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}
    return out if isinstance(out, dict) else {}


def _list(v: Any) -> list:
    return v if isinstance(v, list) else []


def _text(v: Any, limit: int) -> str | None:
    return v.strip()[:limit] or None if isinstance(v, str) else None


def _quote(v: Any) -> str | None:
    words = v.split() if isinstance(v, str) else []
    return " ".join(words[:QUOTE_WORDS]) + (" …" if len(words) > QUOTE_WORDS else "") if words else None


def parts(found: dict[str, Any], claim_text: str) -> list[Part]:
    """The parts of a claim. With none usable the claim stands whole; with none marked core, all are."""
    out = [Part(t, x.get("core") is not False, x["basis"] if x.get("basis") in BASES else "official_record")
           for x in _list(found.get("parts")) if isinstance(x, dict) and (t := _text(x.get("text"), 400))][:MAX_PARTS]
    out = out or [Part(claim_text)]
    return out if any(p.core for p in out) else [Part(p.text, True, p.basis) for p in out]


def look_for(found: dict[str, Any]) -> list[str]:
    return [t for x in _list(found.get("look_for")) if (t := _text(x, 80))][:8]


def candidates(found: dict[str, Any], redirect_hosts: tuple[str, ...]) -> list[SourceReading]:
    out, seen = [], set()
    for x in _list(found.get("candidates")):
        url = x.get("url") if isinstance(x, dict) else None
        if not isinstance(url, str) or not url.startswith(("http://", "https://")) or not host(url) or url in seen:
            continue
        seen.add(url)
        bad = under(url, redirect_hosts)
        out.append(SourceReading(url, _text(x.get("title"), 300), _text(x.get("publisher"), 200),
                                 skipped="search redirect link, not a page" if bad else None))
    return out[:MAX_CANDIDATES]


def under(url: str, hosts: tuple[str, ...]) -> bool:
    h = host(url)
    return any(h == b or h.endswith("." + b) for b in hosts)


def reading(text: str, source: SourceReading, n_parts: int, via: str) -> SourceReading:
    got = obj(text)
    if got.get("page_read") is False:
        return SourceReading(source.url, source.title, source.publisher, via=via)
    out = []
    for p in _list(got.get("parts")):
        i = p.get("i") if isinstance(p, dict) else None
        if type(i) is not int or not 0 <= i < n_parts:
            continue
        v = p.get("verdict")
        v = v if v in ("confirmed", "differs", "contradicted") else "not_addressed"
        missing = tuple(m for x in _list(p.get("missing")) if (m := _text(x, 120)))[:5] if v == "confirmed" else ()
        differs = _text(p.get("differs"), 300) if v in ("differs", "contradicted") else None
        facts = tuple(f for x in _list(p.get("facts")) if (f := _text(x, 300)))[:8] if v == "not_addressed" else ()
        out.append(PartReading(i, v, missing, differs, _quote(p.get("quote")), _text(p.get("note"), 300), facts))
    if got.get("page_read") is not True or not out:     # an empty answer is not a page that was read and said nothing
        return SourceReading(source.url, source.title, source.publisher, skipped=NO_ANSWER, via=via)
    return SourceReading(source.url, source.title, source.publisher, got.get("official") is True, True, None, via,
                         tuple(out), _text(got.get("published_on"), 40), _text(got.get("later_change"), 400))


def joined(text: str, pages: dict[int, list[SourceReading]]) -> list[SourceReading]:
    """One reading for each part that was decided by comparing figures from several pages. It is official only when all
    of those pages are."""
    got = reading(json.dumps(obj(text) | {"page_read": True}), SourceReading(""), max(pages) + 1, "joined")
    return [SourceReading(ss[0].url, ss[0].title, ss[0].publisher, all(s.official for s in ss), True, None, "joined",
                          (p,), also=tuple(s.url for s in ss[1:]))
            for p in got.parts if p.verdict in DECISIVE and (ss := pages.get(p.index))]
