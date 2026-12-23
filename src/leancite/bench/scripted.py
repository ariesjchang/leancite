"""A stand-in provider for the dry run. It gives MADE-UP answers with a known pattern of mistakes, through the same
prompts, parsing and rules as a real run, so the score is known in advance. It says nothing about any model."""

from __future__ import annotations

import json
import re
from decimal import Decimal

from ..model import Answer
from ..web import Page
from .data import Item

COST = {"low": Decimal("0.04"), "medium": Decimal("0.08"), "high": Decimal("0.10")}
READ_COST = Decimal("0.01")
WRONGLY_CONFIRMS = {"high": 1, "medium": 2, "low": 3}      # of the refuted claims, in id order
UNSETTLED = {"high": 0, "medium": 0, "low": 5}             # of the supported claims, in id order


class Scripted:
    name = "scripted (made-up answers)"

    def __init__(self, items: list[Item]):
        self.by_text = {i.text: i for i in items}
        self.order = {label: sorted(i.id for i in items if i.label == label) for label in ("refuted", "supported")}
        self.prompts: list[str] = []

    def _item(self, prompt: str) -> Item:
        self.prompts.append(prompt)
        return self.by_text[re.search(r"^Claim: (.*)$", prompt, re.MULTILINE)[1]]

    def _verdict(self, item: Item, effort: str) -> str:
        if item.label == "refuted":
            return "confirmed" if item.id in self.order["refuted"][:WRONGLY_CONFIRMS[effort]] else "differs"
        return "not_addressed" if item.id in self.order["supported"][:UNSETTLED[effort]] else "confirmed"

    def search(self, prompt: str, effort: str) -> Answer:
        i = self._item(prompt)
        body = {"checkable": False, "why_not": "made up"} if i.label == "unverifiable" else {
            "checkable": True, "parts": [{"text": i.text, "core": True, "basis": "official_record"}],
            "candidates": [{"url": f"https://record.example/{effort}/{i.id}", "title": "made up", "publisher": "x"}]}
        return Answer(json.dumps(body), COST[effort], self.name, searches=1)

    def read(self, prompt: str, page: Page) -> Answer:
        text = re.sub(r" \(as of .*?; said by .*?\)$", "", prompt, flags=re.MULTILINE)
        i = self._item(text)
        return Answer(json.dumps({"page_read": True, "official": True, "parts": [
            {"i": 0, "verdict": self._verdict(i, str(page.content)), "missing": []}]}), READ_COST, self.name)

    def recall(self, prompt: str, effort: str) -> Answer:
        self._item(prompt)
        return Answer('{"verdict": "unknown"}', READ_COST, self.name)

    def worst_case(self, step: str, effort: str) -> Decimal:
        return COST[effort] if step == "search" else READ_COST

    def fetch(self, url: str) -> Page:
        return Page("text/plain", url.split("/")[3])         # the page only carries which effort asked for it

    def allow(self, url: str) -> tuple[bool, str]:
        return True, "made up"
