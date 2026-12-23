from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

LABELS = ("supported", "refuted", "unverifiable")
SETS = ("simple", "harder")


@dataclass(frozen=True)
class Item:
    id: str
    text: str
    label: str
    split: str
    set: str
    lang: str
    domain: str
    trap: str
    as_of: str


def load(path: Path, split: str | None = None, only: str | None = None) -> list[Item]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        out.append(Item(**{k: d[k] for k in Item.__dataclass_fields__}))
    if len({i.id for i in out}) != len(out) or any(i.label not in LABELS or i.set not in SETS for i in out):
        raise ValueError("claim ids must be unique, and labels and sets known")
    return [i for i in out if split in (None, i.split) and only in (None, i.set)]


def fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
