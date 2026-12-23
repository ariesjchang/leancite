"""Live providers: Claude and OpenAI, each with its own web search tool.

They are set up alike, so that a comparison is fair: the same prompts, the same cap on searches, the same limits on
output, and pages turned into the same plain text before either model reads them. Keys come from the environment and are
never written anywhere. Prices are list prices read on 22 December 2026; check them before a paid run."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlsplit

import httpx

from . import web
from .model import Answer
from .web import Page

MAX_SEARCHES = 6                          # in one search call
SEARCH_OUTPUT, READ_OUTPUT = 24_000, 12_000    # output tokens, thinking included
READ_EFFORT = "medium"                    # the same in every setup, so that only the search effort varies
SEARCH_INPUT, READ_INPUT, RECALL_INPUT = 200_000, 100_000, 5_000    # input tokens reserved: assumptions, not limits
WAITS = (5, 20, 60)                       # seconds before each retry
BUSY = (429, 500, 502, 503, 529)
MILLION = Decimal(1_000_000)


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class Price:
    """US$ for a million tokens, and for one search."""
    input: Decimal
    output: Decimal
    cache_read: Decimal
    cache_write: Decimal
    cache_write_long: Decimal
    search: Decimal = Decimal("0.01")


SONNET = Price(Decimal(2), Decimal(10), Decimal("0.10"), Decimal("2.50"), Decimal(4))
SOL = Price(Decimal(2), Decimal(10), Decimal("0.10"), Decimal("2.50"), Decimal(5))


class _Live:
    """What both providers share: posting a request, retrying when it is safe, and fetching pages."""
    vendor: str
    model: str
    key_name: str
    price: Price

    def __init__(self, key: str | None = None, *, api: httpx.Client | None = None, pages: httpx.Client | None = None,
                 contact: str | None = None, sleep: Callable[[float], None] = time.sleep):
        self._key = key or os.environ.get(self.key_name, "")
        if not self._key:
            raise ProviderError(f"set {self.key_name} in your shell first")
        self._api = api or httpx.Client(timeout=900)
        self._pages = pages or httpx.Client()
        self._sleep = sleep
        contact = contact or os.environ.get("LEANCITE_CONTACT")
        self._agent = f"leancite/0.1 (respects robots.txt; {contact})" if contact else web.USER_AGENT
        self._robots: dict[str, tuple[bool, str]] = {}

    @property
    def name(self) -> str:
        return f"{self.vendor} {self.model}, up to {MAX_SEARCHES} searches, reads at {READ_EFFORT}"

    def _headers(self) -> dict[str, str]:
        raise NotImplementedError

    def _post(self, url: str, body: dict) -> dict:
        """Retries only when the provider answered that it was busy. A dropped connection is not retried, because the
        call may have been billed; the spending ledger keeps its reservation, and a new run repeats the claim."""
        for wait in (*WAITS, None):
            r = self._api.post(url, json=body, headers=self._headers())
            if r.status_code == 200:
                return r.json()
            if r.status_code not in BUSY or wait is None:
                break
            self._sleep(wait)
        if r.status_code in (401, 403):   # the message can repeat part of the key
            raise ProviderError(f"{self.vendor} refused the key or the model (HTTP {r.status_code})")
        raise ProviderError(f"{self.vendor} answered HTTP {r.status_code}: {r.text[:300]}")

    def _ask(self, prompt: str, effort: str, max_output: int, search: bool) -> Answer:
        raise NotImplementedError

    def search(self, prompt: str, effort: str) -> Answer:
        return self._ask(prompt, effort, SEARCH_OUTPUT, True)

    def read(self, prompt: str, page: Page) -> Answer:
        return self._ask(f"{prompt}\n\n<page>\n{web.as_text(page)}\n</page>", READ_EFFORT, READ_OUTPUT, False)

    def recall(self, prompt: str, effort: str) -> Answer:
        return self._ask(prompt, effort, SEARCH_OUTPUT, False)

    def worst_case(self, step: str, effort: str) -> Decimal:
        """What to reserve. Output and searches are capped by the request. Input is not, so this is an assumption, and
        the ledger stops the run if a call goes over it."""
        tokens_in, out, n = {"search": (SEARCH_INPUT, SEARCH_OUTPUT, MAX_SEARCHES),
                             "read": (READ_INPUT, READ_OUTPUT, 0),
                             "recall": (RECALL_INPUT, SEARCH_OUTPUT, 0)}[step]
        p = self.price
        return (tokens_in * p.cache_write + out * p.output) / MILLION + n * p.search

    def allow(self, url: str) -> tuple[bool, str]:
        if not web.is_public(url):
            return False, "not a public address"
        u = urlsplit(url)
        if u.path == "/robots.txt":
            return True, "allowed"
        # robots.txt is asked for each address: a run is small, and the rules differ by path
        if url not in self._robots:
            self._robots[url] = web.robots_allows(self._pages, url, self._agent)
        return self._robots[url]

    def fetch(self, url: str) -> Page | None:
        return web.fetch(self._pages, url, self.allow, user_agent=self._agent)


class Claude(_Live):
    vendor, model, key_name, price = "Claude", "claude-sonnet-5-6", "ANTHROPIC_API_KEY", SONNET
    URL = "https://api.anthropic.com/v1/messages"
    MAX_CONTINUES = 3

    def _headers(self) -> dict[str, str]:
        return {"x-api-key": self._key, "anthropic-version": "2023-06-01"}

    def _ask(self, prompt: str, effort: str, max_output: int, search: bool) -> Answer:
        messages = [{"role": "user", "content": prompt}]
        body = {"model": self.model, "max_tokens": max_output, "output_config": {"effort": effort},
                "messages": messages}
        if search:
            body["tools"] = [{"type": "web_search_20250305", "name": "web_search", "max_uses": MAX_SEARCHES}]
        cost, tokens_in, tokens_out, searches, known = Decimal(0), 0, 0, 0, True
        for _ in range(self.MAX_CONTINUES + 1):
            d = self._post(self.URL, body)
            u, p = d["usage"], self.price
            fresh, read = u["input_tokens"], u.get("cache_read_input_tokens") or 0
            written = u.get("cache_creation_input_tokens") or 0
            long = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
            cost += (fresh * p.input + read * p.cache_read + (written - long) * p.cache_write
                     + long * p.cache_write_long + u["output_tokens"] * p.output) / MILLION
            tokens_in, tokens_out = tokens_in + fresh + read + written, tokens_out + u["output_tokens"]
            n = (u.get("server_tool_use") or {}).get("web_search_requests")
            asked = any(b.get("type") == "server_tool_use" and b.get("name") == "web_search" for b in d["content"])
            if n is None and asked:
                known = False
            searches += n or 0
            if d["stop_reason"] != "pause_turn":
                break
            messages.append({"role": "assistant", "content": d["content"]})
        text = "".join(b["text"] for b in d["content"] if b.get("type") == "text")
        return Answer(text, cost + searches * self.price.search, d["model"], tokens_in, tokens_out,
                      searches if known else None, known, complete=d["stop_reason"] == "end_turn")


class OpenAI(_Live):
    vendor, model, key_name, price = "OpenAI", "gpt-6.2-sol", "OPENAI_API_KEY", SOL
    URL = "https://api.openai.com/v1/responses"
    LONG_INPUT = 272_000                  # above this a request is priced higher

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._key}"}

    def _ask(self, prompt: str, effort: str, max_output: int, search: bool) -> Answer:
        body = {"model": self.model, "input": prompt, "reasoning": {"effort": effort}, "max_output_tokens": max_output,
                "store": False}
        if search:
            body |= {"tools": [{"type": "web_search"}], "max_tool_calls": MAX_SEARCHES}
        d = self._post(self.URL, body)
        u, p = d["usage"], self.price
        details = u.get("input_tokens_details") or {}
        read, written = details.get("cached_tokens") or 0, details.get("cache_write_tokens") or 0
        # The documentation's example counts cached and written tokens inside input_tokens.
        fresh = u["input_tokens"] - read - written
        cost = (fresh * p.input + read * p.cache_read + written * p.cache_write) / MILLION
        paid_out = u["output_tokens"] * p.output / MILLION
        # The usage does not say whether one long request or several short ones made up a large total, so the higher
        # price is used and the cost is marked as not measured.
        long = u["input_tokens"] > self.LONG_INPUT
        cost = cost * 2 + paid_out * Decimal("1.5") if long else cost + paid_out
        # Opening a page, or finding text in one, also makes a web_search_call. Only a search is documented as billed.
        # Now and then an item comes without its type. It is counted as a search, and the cent it may cost is marked.
        kinds = [(x.get("action") or {}).get("type") for x in d["output"] if x["type"] == "web_search_call"]
        untyped = kinds.count(None)
        searches = kinds.count("search") + untyped
        text = "".join(c["text"] for x in d["output"] if x["type"] == "message" for c in x["content"]
                       if c["type"] == "output_text")
        return Answer(text, cost + searches * p.search, d["model"], u["input_tokens"], u["output_tokens"],
                      searches, not long, untyped * p.search, d["status"] == "completed" and bool(text))


PROVIDERS: dict[str, type[_Live]] = {"claude": Claude, "openai": OpenAI}
