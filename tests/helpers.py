from __future__ import annotations

import json
from decimal import Decimal

from leancite import Answer
from leancite.web import Page

SEARCH, READ = Decimal("0.01"), Decimal("0.005")


def part(text, core=True, basis="official_record"):
    return {"text": text, "core": core, "basis": basis}


def says(i, verdict, **more):
    return {"i": i, "verdict": verdict, "quote": "q", "note": "n", **more}


def page(*parts, official=True, **more):
    return {"page_read": True, "official": official, "parts": list(parts), **more}


class World:
    """A small web: what each search answers, and what a reader says of each page."""

    def __init__(self, searches, pages=None, refuse=(), join=None):
        self.searches, self.pages, self.refuse, self.join = list(searches), pages or {}, refuse, join
        self.joined = []
        self.search_prompts, self.read_urls, self.fetched = [], [], []

    def search(self, prompt):
        self.search_prompts.append(prompt)
        x = self.searches[len(self.search_prompts) - 1]
        return Answer(x if isinstance(x, str) else json.dumps(x), SEARCH, searches=1)

    def fetch(self, url):
        self.fetched.append(url)
        return Page("text/plain", url) if url in self.pages else None

    def read(self, prompt, page):
        if prompt.startswith("No single page settles"):
            self.joined.append((prompt, page.content))
            return Answer(self.join if isinstance(self.join, str) else json.dumps(self.join), READ)
        assert f"page at {page.content} " in prompt
        self.read_urls.append(page.content)
        x = self.pages[page.content]
        return Answer(x if isinstance(x, str) else json.dumps(x), READ)

    def allow(self, url):
        return (False, "robots.txt disallows it") if any(r in url for r in self.refuse) else (True, "allowed")


def found(parts, *urls):
    return {"checkable": True, "parts": parts, "candidates": [{"url": u} for u in urls]}
