"""Fetching a page: robots.txt first, public addresses only, every redirect checked again. Then its text, and for a
long page the passages that matter."""

from __future__ import annotations

import io
import ipaddress
import logging
import math
import re
import socket
from collections.abc import Callable
from dataclasses import dataclass
from html import unescape
from urllib import robotparser
from urllib.parse import urlsplit

import httpx
from pypdf import PdfReader

USER_AGENT = "leancite/0.1 (respects robots.txt)"
MAX_BYTES, MAX_TEXT, MAX_REDIRECTS = 12_000_000, 3_000_000, 5
MAX_CHARS = 60_000                        # what a reader is given of one page
MAX_PDF_PAGES = 400
MOVED = (301, 302, 303, 307, 308)
SHELL_TEXT, SHELL_HTML = 300, 5_000       # a page this large with this little text fills itself in with JavaScript
CHUNK = 2_000
GAP = "\n[... part of the page is left out here ...]\n"
logging.getLogger("pypdf").setLevel(logging.ERROR)    # it prints whole font tables over fonts it cannot fully read


@dataclass(frozen=True)
class Page:
    mime: str                             # "text/plain" or "application/pdf"
    content: str | bytes


def is_public(url: str, resolve: Callable = socket.getaddrinfo) -> bool:
    """Whether a URL leads to the public internet. A model proposes the URLs, so one may name an internal address.
    The check resolves the name before the request does, so it does not stop a DNS answer that changes in between."""
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    try:
        found = {ipaddress.ip_address(x[4][0].split("%")[0]) for x in resolve(u.hostname, None)}
    except (OSError, ValueError, UnicodeError):
        return False
    return bool(found) and all(a.is_global and not a.is_multicast for a in found)


def robots_allows(client: httpx.Client, url: str, user_agent: str = USER_AGENT,
                  public: Callable[[str], bool] = is_public) -> tuple[bool, str]:
    u = urlsplit(url)
    at = f"{u.scheme}://{u.netloc}/robots.txt"
    try:
        for _ in range(MAX_REDIRECTS + 1):
            r = client.get(at, timeout=20, headers={"User-Agent": user_agent}, follow_redirects=False)
            if r.status_code not in MOVED:
                break
            at = str(r.url.join(r.headers.get("location", "")))
            if not public(at):
                return False, "robots.txt leads to an address that is not public"
    except (httpx.HTTPError, httpx.InvalidURL):
        return False, "robots.txt could not be reached"
    if r.status_code in (404, 410):
        return True, "no robots.txt"
    if r.status_code != 200:
        return False, f"robots.txt answered HTTP {r.status_code}"
    rp = robotparser.RobotFileParser()
    rp.parse(r.text.splitlines())
    return (True, "allowed") if rp.can_fetch(user_agent, url) else (False, "robots.txt disallows it")


def html_text(html: str) -> str:
    # ix:header holds a company filing's hidden machine data: thousands of characters that no reader sees
    t = re.sub(r"(?is)<(script|style|noscript|ix:header)[^>]*>.*?</\1>", " ", html)
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|h\d|li|tr)>", "\n", t)
    t = unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", t)).strip()


def as_text(page: Page) -> str:
    """The page as plain text. A PDF is read here, not by a provider, so every model sees the same words. A scanned or
    damaged one gives none."""
    if isinstance(page.content, str):
        return page.content
    out, size = [], 0
    try:
        for p in PdfReader(io.BytesIO(page.content)).pages[:MAX_PDF_PAGES]:
            out.append(p.extract_text() or "")
            size += len(out[-1])
            if size > MAX_TEXT:
                break
    except Exception:                     # pypdf raises many kinds of error on damaged files
        pass
    return "\n".join(out)[:MAX_TEXT].strip()


def excerpt(text: str, terms: list[str], limit: int = MAX_CHARS) -> str:
    """A long page cut to `limit`: its start, then the passages that use the terms, rare terms counting for more, each
    with its neighbours, in the page's own order. An annual report states net income far beyond any fixed cut."""
    if len(text) <= limit:
        return text
    chunks = [""]
    for line in text.splitlines(keepends=True):
        for piece in (line[i:i + CHUNK] for i in range(0, len(line), CHUNK)):
            if len(chunks[-1]) + len(piece) > CHUNK:
                chunks.append("")
            chunks[-1] += piece
    phrases = {t.lower().strip() for t in terms}
    words = {w for t in phrases for w in re.findall(r"\w{3,}", t)}
    low, score = [c.lower() for c in chunks], [0.0] * len(chunks)
    for t in (phrases | words) - {""}:
        hits = [i for i, c in enumerate(low) if t in c]
        for i in hits:
            score[i] += math.log(1 + len(chunks) / len(hits))
    best = sorted((i for i in range(len(chunks)) if score[i]), key=lambda i: (-score[i], i))
    kept, room = set(), limit
    for i in [0, *(b + step for b in best for step in (0, -1, 1)), *range(len(chunks))]:
        if i in kept or not 0 <= i < len(chunks):
            continue
        room -= len(chunks[i]) + len(GAP)
        if room < 0:
            break
        kept.add(i)
    out, last = [], -1
    for i in sorted(kept):
        out += [GAP] * (i != last + 1) + [chunks[i]]
        last = i
    return "".join(out) + GAP * (last != len(chunks) - 1)


def fetch(client: httpx.Client, url: str, allow: Callable[[str], tuple[bool, str]],
          public: Callable[[str], bool] = is_public, user_agent: str = USER_AGENT) -> Page | None:
    """The page's text, its PDF bytes, or None. The text is empty when the page needs JavaScript to show any. `allow`
    (robots.txt and blocked hosts) judges every address on the way, redirects included."""
    for _ in range(MAX_REDIRECTS):
        if not public(url) or not allow(url)[0]:
            return None
        try:
            with client.stream("GET", url, timeout=30, follow_redirects=False,
                               headers={"User-Agent": user_agent}) as r:
                if r.status_code in MOVED:
                    url = str(r.url.join(r.headers.get("location", "")))
                    continue
                if r.status_code != 200:
                    return None
                body = b""
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        return None
                mime = r.headers.get("content-type", "").split(";")[0].strip().lower()
                encoding = r.encoding or "utf-8"
        except (httpx.HTTPError, httpx.InvalidURL):
            return None
        if mime == "application/pdf":
            return Page(mime, body)
        if not (mime.startswith("text/") or "html" in mime or "xml" in mime or "json" in mime):
            return None
        text = body.decode(encoding, "replace")
        if "html" in mime:
            size, text = len(text), html_text(text)
            if len(text) < SHELL_TEXT and size > SHELL_HTML:
                text = ""
        return Page("text/plain", text[:MAX_TEXT])
    return None
