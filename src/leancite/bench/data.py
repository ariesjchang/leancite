from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

LABELS = ("supported", "refuted", "unverifiable")
SETS = ("simple", "harder")               # of this benchmark; claims that name no set are "own"


@dataclass(frozen=True)
class Item:
    """A claim. Only the first three fields are needed; `as_of` is the date it should be judged by."""
    id: str
    text: str
    label: str
    split: str = "test"
    set: str = "own"
    lang: str = ""
    domain: str = ""
    trap: str = ""
    as_of: str = "-"


def load(path: Path, split: str | None = None, only: str | None = None) -> list[Item]:
    out = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        d = json.loads(line)
        if any(not isinstance(d.get(k), str) or not d[k].strip() for k in ("id", "text", "label")):
            raise ValueError(f"{path}, line {n}: a claim needs an id, a text and a label")
        if d["label"] not in LABELS:
            raise ValueError(f"{path}, line {n}: the label must be one of {', '.join(LABELS)}")
        out.append(Item(**{k: d[k] for k in Item.__dataclass_fields__ if k in d}))
    if len({i.id for i in out}) != len(out) or any(i.set not in (*SETS, "own") for i in out):
        raise ValueError("claim ids must be unique, and sets known")
    return [i for i in out if split in (None, i.split) and only in (None, i.set)]


def fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
