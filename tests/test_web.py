import io

import httpx
import pytest
from pypdf import PdfWriter

from leancite import web

YES = lambda u: (True, "")  # noqa: E731
PUBLIC = lambda u: True  # noqa: E731


def client(pages):
    seen = []

    def answer(request):
        seen.append(str(request.url))
        return pages[str(request.url)]
    c = httpx.Client(transport=httpx.MockTransport(answer))
    c.seen = seen
    return c


def test_html_pdf_and_other_types():
    pdf, zipped = {"content-type": "application/pdf"}, {"content-type": "application/zip"}
    c = client({"https://a.example/h": httpx.Response(200, html="<script>x()</script><p>35 &amp; up</p>"),
                "https://a.example/p": httpx.Response(200, headers=pdf, content=b"%PDF"),
                "https://a.example/z": httpx.Response(200, headers=zipped, content=b"PK"),
                "https://a.example/no": httpx.Response(403)})
    assert web.fetch(c, "https://a.example/h", YES, PUBLIC) == web.Page("text/plain", "35 & up")
    assert web.fetch(c, "https://a.example/p", YES, PUBLIC).mime == "application/pdf"
    assert web.fetch(c, "https://a.example/z", YES, PUBLIC) is None
    assert web.fetch(c, "https://a.example/no", YES, PUBLIC) is None


def test_a_redirect_is_checked_like_any_other_address():
    pages = {"https://a.example/1": httpx.Response(302, headers={"location": "https://no.example/2"}),
             "https://no.example/2": httpx.Response(200, text="secret")}
    c = client(pages)
    assert web.fetch(c, "https://a.example/1", lambda u: ("no." not in u, ""), PUBLIC) is None
    assert web.fetch(c, "https://a.example/1", YES, lambda u: "no." not in u) is None
    assert "https://no.example/2" not in c.seen
    loop = client({"https://a.example/1": httpx.Response(302, headers={"location": "/1"})})
    assert web.fetch(loop, "https://a.example/1", YES, PUBLIC) is None and len(loop.seen) == web.MAX_REDIRECTS


def test_a_page_too_large_is_dropped(monkeypatch):
    monkeypatch.setattr(web, "MAX_BYTES", 10)
    assert web.fetch(client({"https://a.example/": httpx.Response(200, text="x" * 11)}), "https://a.example/", YES,
                     PUBLIC) is None


@pytest.mark.parametrize("address, public", [("93.184.216.34", True), ("127.0.0.1", False), ("10.0.0.5", False),
                                              ("169.254.169.254", False), ("::1", False), ("fe80::1%eth0", False)])
def test_only_public_addresses(address, public):
    assert web.is_public("https://x.example/", lambda h, p: [(0, 0, 0, "", (address, 0))]) is public


def test_one_private_address_among_public_ones_is_enough_to_refuse():
    mixed = [(0, 0, 0, "", ("93.184.216.34", 0)), (0, 0, 0, "", ("10.0.0.1", 0))]
    assert not web.is_public("https://x.example/", lambda h, p: mixed)
    assert not web.is_public("file:///etc/passwd")


def test_robots():
    def ask(r):
        return web.robots_allows(client({"https://a.example/robots.txt": r}), "https://a.example/p")[0]
    assert ask(httpx.Response(404)) and ask(httpx.Response(200, text="User-agent: *\nDisallow: /other"))
    assert not ask(httpx.Response(200, text="User-agent: *\nDisallow: /")) and not ask(httpx.Response(500))


def test_a_moved_robots_file_is_followed_but_never_to_a_private_address():
    def ask(rules, public=PUBLIC):
        c = client({"https://a.example/robots.txt": httpx.Response(302, headers={"location": "https://b.example/r"}),
                    "https://b.example/r": httpx.Response(200, text=rules)})
        return web.robots_allows(c, "https://a.example/p", public=public)[0], len(c.seen)
    assert ask("User-agent: *\nAllow: /") == (True, 2) and ask("User-agent: *\nDisallow: /") == (False, 2)
    assert ask("User-agent: *\nAllow: /", lambda u: "b." not in u) == (False, 1)
    loop = client({"https://a.example/robots.txt": httpx.Response(302, headers={"location": "/robots.txt"})})
    assert not web.robots_allows(loop, "https://a.example/p", public=PUBLIC)[0]


def test_a_page_that_needs_javascript_gives_no_text_and_a_short_plain_one_does():
    shell = "<script>" + "x" * 90_000 + "</script><p>This application supports most recent browsers.</p>"
    c = client({"https://a.example/app": httpx.Response(200, html=shell),
                "https://a.example/note": httpx.Response(200, html="<p>The rate is 35%.</p>")})
    assert web.fetch(c, "https://a.example/app", YES, PUBLIC) == web.Page("text/plain", "")
    assert web.fetch(c, "https://a.example/note", YES, PUBLIC).content == "The rate is 35%."


def test_a_damaged_or_empty_pdf_gives_no_text():
    w, f = PdfWriter(), io.BytesIO()
    w.add_blank_page(100, 100)
    w.write(f)
    for body in (f.getvalue(), b"%PDF-1.4 broken"):
        assert web.as_text(web.Page("application/pdf", body)) == ""


def test_hidden_filing_data_is_dropped():
    assert web.html_text("<ix:header><p>P1Y</p></ix:header><p>Form 10-K</p>") == "Form 10-K"


FILLER = "".join(f"Line {i} on risk factors and other matters.\n" for i in range(5000))
REPORT = "Apple Inc. annual report\n" + FILLER + "(in millions) 2024 2023\nNet income $ 93,736 $ 96,995\n" + FILLER


def test_a_long_page_keeps_its_start_and_the_passage_that_matters():
    at = REPORT.index("93,736")
    assert at > web.MAX_CHARS and len(REPORT) > 5 * web.MAX_CHARS
    got = web.excerpt(REPORT, ["Apple reported net income of $97.00 billion for fiscal 2024.", "Net income"])
    assert got.startswith("Apple Inc.") and "(in millions) 2024 2023\nNet income $ 93,736" in got
    assert web.GAP in got and len(got) <= web.MAX_CHARS + len(web.GAP)
    assert got.index("Apple Inc.") < got.index(web.GAP) < got.index("93,736")


def test_a_short_page_is_whole_and_a_long_one_without_the_terms_keeps_its_beginning():
    assert web.excerpt("short", ["x"]) == "short"
    got = web.excerpt(REPORT, ["zzz", ""])
    assert REPORT.startswith(got.removesuffix(web.GAP)) and len(got) > 0.9 * web.MAX_CHARS
    assert len(web.excerpt("x" * 200_000, ["y"])) <= web.MAX_CHARS + len(web.GAP)
