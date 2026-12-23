import json
from decimal import Decimal as D
from pathlib import Path

import httpx
import pytest

from leancite import cli, providers
from leancite.bench import data, smoke
from leancite.bench.run import run, setup
from leancite.bench.scripted import Scripted
from leancite.providers import MAX_SEARCHES, PROVIDERS, Claude, OpenAI, ProviderError
from leancite.web import Page

CLAIMS = Path(__file__).parents[1] / "benchmark" / "claims.jsonl"
SMOKE = smoke.pick(data.load(CLAIMS, "dev"))


def live(cls, *replies):
    """A provider whose API gives these replies in turn: a dict is a 200, a number is a failing status."""
    sent, waits, left = [], [], list(replies)

    def answer(request):
        sent.append(json.loads(request.content))
        x = left.pop(0)
        return httpx.Response(200, json=x) if isinstance(x, dict) else httpx.Response(x, text="key sk-secret is wrong")

    p = cls("sk-secret", api=httpx.Client(transport=httpx.MockTransport(answer)), sleep=waits.append)
    return p, sent, waits


def claude(text="{}", searches=None, stop="end_turn", **usage):
    u = {"input_tokens": 0, "output_tokens": 0} | usage
    if searches is not None:
        u["server_tool_use"] = {"web_search_requests": searches}
    return {"model": "claude-sonnet-5-6", "stop_reason": stop, "usage": u, "content": [{"type": "text", "text": text}]}


def openai(text="{}", actions=(), status="completed", details=None, tokens_in=0, tokens_out=0):
    out = [{"type": "web_search_call", "status": "completed", "action": {"type": a} if a else None} for a in actions]
    return {"model": "gpt-6.2-sol", "status": status,
            "usage": {"input_tokens": tokens_in, "output_tokens": tokens_out, "input_tokens_details": details or {}},
            "output": [*out, {"type": "message", "content": [{"type": "output_text", "text": text}]}]}


# --- cost

def test_claude_cost_counts_every_kind_of_token_and_each_search():
    p, sent, _ = live(Claude, claude("hi", 3, input_tokens=100_000, output_tokens=10_000,
                                     cache_read_input_tokens=1_000_000, cache_creation_input_tokens=100_000))
    a = p.search("q", "low")
    assert a.cost_usd == D("0.20") + D("0.10") + D("0.10") + D("0.25") + D("0.03")
    assert (a.text, a.searches, a.cost_is_measured, a.complete, a.input_tokens) == ("hi", 3, True, True, 1_200_000)
    assert sent[0]["tools"][0]["max_uses"] == MAX_SEARCHES and sent[0]["output_config"] == {"effort": "low"}


def test_openai_cost_takes_cached_tokens_out_of_the_input_and_bills_only_searches():
    p, sent, _ = live(OpenAI, openai("hi", ("search", "open_page", "search", "find_in_page"), tokens_in=200_000,
                                     tokens_out=10_000,
                                     details={"cached_tokens": 100_000, "cache_write_tokens": 40_000}))
    a = p.search("q", "high")
    assert a.cost_usd == D("0.12") + D("0.01") + D("0.10") + D("0.10") + D("0.02")
    assert (a.searches, a.cost_is_measured, a.complete) == (2, True, True)
    assert sent[0]["max_tool_calls"] == MAX_SEARCHES and sent[0]["reasoning"] == {"effort": "high"}
    assert sent[0]["store"] is False


def test_an_unreported_search_count_is_never_taken_for_none():
    hidden = claude()
    hidden["content"].insert(0, {"type": "server_tool_use", "name": "web_search", "input": {}})
    a = live(Claude, hidden)[0].search("q", "low")
    assert a.searches is None and not a.cost_is_measured
    a = live(OpenAI, openai(actions=("search", None)))[0].search("q", "low")
    assert (a.searches, a.cost_usd, a.unsure_usd, a.cost_is_measured) == (2, D("0.02"), D("0.01"), True)
    for cls, reply in ((Claude, claude()), (OpenAI, openai())):
        a = live(cls, reply)[0].search("q", "low")
        assert a.searches == 0 and a.cost_is_measured


def test_a_very_long_openai_request_takes_the_higher_price_and_is_not_called_measured():
    a = live(OpenAI, openai(tokens_in=300_000, tokens_out=10_000))[0].search("q", "low")
    assert a.cost_usd == D("1.20") + D("0.15") and not a.cost_is_measured


def test_a_paused_claude_turn_is_continued_and_every_request_is_paid_for():
    p, sent, _ = live(Claude, claude("part", 2, "pause_turn", input_tokens=1000), claude("done", 1, input_tokens=2000))
    a = p.search("q", "low")
    assert (a.text, a.searches, a.cost_usd) == ("done", 3, D("0.006") + D("0.03"))
    assert sent[1]["messages"][1] == {"role": "assistant", "content": [{"type": "text", "text": "part"}]}


def test_reading_and_recall_cannot_search_and_only_search_effort_varies():
    for cls, reply in ((Claude, claude()), (OpenAI, openai())):
        p, sent, _ = live(cls, reply, reply)
        p.read("prompt", Page("text/plain", "words"))
        p.recall("prompt", "high")
        assert all("tools" not in b for b in sent) and "words" in json.dumps(sent[0])
        assert "medium" in json.dumps(sent[0]) and "high" in json.dumps(sent[1])
        assert p.worst_case("search", "high") < D(1) and p.worst_case("read", "low") < D("0.5")


# --- failures

@pytest.mark.parametrize("cls,cut", [(Claude, claude(stop="max_tokens")), (Claude, claude(stop="refusal")),
                                     (OpenAI, openai(status="incomplete")), (OpenAI, openai(text=""))])
def test_a_cut_or_declined_answer_is_marked(cls, cut):
    assert not live(cls, cut)[0].search("q", "low").complete


def test_a_busy_provider_is_retried_and_other_errors_are_not():
    p, sent, waits = live(Claude, 529, 429, claude("ok"))
    assert p.recall("q", "low").text == "ok" and waits == [5, 20]
    p, sent, waits = live(OpenAI, 400)
    with pytest.raises(ProviderError):
        p.recall("q", "low")
    assert len(sent) == 1 and not waits


def test_a_refused_key_never_appears_in_the_error(monkeypatch):
    with pytest.raises(ProviderError) as e:
        live(OpenAI, 401)[0].recall("q", "low")
    assert "secret" not in str(e.value)
    for cls in PROVIDERS.values():
        monkeypatch.delenv(cls.key_name, raising=False)
        with pytest.raises(ProviderError):
            cls()


# --- pages

def test_the_contact_address_reaches_the_site(monkeypatch):
    seen = []
    monkeypatch.setattr(providers.web, "is_public", lambda url: True)

    def site(r):
        seen.append(r.headers["user-agent"])
        return httpx.Response(404 if "robots" in r.url.path else 200, text="t")

    pages = httpx.Client(transport=httpx.MockTransport(site))
    p = Claude("k", pages=pages, contact="me@example.org")
    assert p.allow("https://a.example/x")[0]
    providers.web.fetch(pages, "https://a.example/x", p.allow, lambda url: True, p._agent)
    assert seen and all("me@example.org" in s for s in seen)


# --- paid commands, with a scripted provider in place of a live one

def test_the_pilot_reports_faults_and_a_forecast_and_shows_progress(tmp_path, monkeypatch, capsys):
    items = data.load(CLAIMS, "dev")
    monkeypatch.setitem(cli.PROVIDERS, "openai", lambda: Scripted(items))
    text = cli.pilot_run(CLAIMS, "openai", tmp_path)
    assert "60 of 60 claims finished" in text and "label refuted" in text and "not results" in text
    assert "300/300" in capsys.readouterr().err
    assert cli.pilot_run(CLAIMS, "openai", tmp_path) == text and not capsys.readouterr().err
    assert "different kind of answer on" in text
    # another version of the code: a new folder, and what the first one spent counts against the limit
    monkeypatch.setattr(cli, "code", lambda: "0" * 16)
    monkeypatch.setattr(cli, "PILOT_LIMIT_USD", D("22"))
    assert cli.pilot_run(CLAIMS, "openai", tmp_path).startswith("Stopped:")
    assert len(list(tmp_path.glob("pilot-openai-*"))) == 2


def test_the_test_run_needs_a_frozen_setup_that_a_pilot_has_passed(tmp_path, monkeypatch):
    class Fake(Scripted):
        def __init__(self, key=None):
            super().__init__(data.load(CLAIMS))

    monkeypatch.setitem(cli.PROVIDERS, "openai", Fake)
    frozen = tmp_path / "frozen.json"
    with pytest.raises(ProviderError, match="60 development claims"):
        cli.freeze(CLAIMS, "openai", tmp_path, frozen)
    with pytest.raises(ValueError, match="frozen"):
        cli.test_run(CLAIMS, "openai", tmp_path, frozen)
    text = cli.pilot_run(CLAIMS, "openai", tmp_path, quick=True, only="simple")
    assert "for the simple claims" in text
    with pytest.raises(ProviderError, match="20 development claims"):       # one set alone is not enough
        cli.freeze(CLAIMS, "openai", tmp_path, frozen)
    assert "20 of 20 claims finished" in cli.pilot_run(CLAIMS, "openai", tmp_path, only="harder")
    assert "40 of 40 claims finished" in text and "high_b" not in text and "| memory" not in text
    assert "Commit and tag" in cli.freeze(CLAIMS, "openai", tmp_path, frozen)
    with monkeypatch.context() as m:      # any later edit to the code is refused
        m.setattr("leancite.bench.run.code", lambda: "0" * 16)
        with pytest.raises(ValueError, match="frozen"):
            cli.test_run(CLAIMS, "openai", tmp_path, frozen)
    with monkeypatch.context() as m:
        m.setattr(cli, "TEST_LIMIT_USD", D(1))
        assert "UNFINISHED" in cli.test_run(CLAIMS, "openai", tmp_path, frozen)
        with pytest.raises(ProviderError, match="not finished"):
            cli.repeat_run(CLAIMS, "openai", tmp_path, frozen)
    got = cli.test_run(CLAIMS, "openai", tmp_path, frozen)
    assert got.startswith("TEST RUN\n") and "162 claims, 74 of them refuted" in got
    monkeypatch.setattr(cli.score, "judge", lambda a, b: (False, ""))
    with pytest.raises(ProviderError, match="nothing to repeat"):
        cli.repeat_run(CLAIMS, "openai", tmp_path, frozen)
    monkeypatch.setattr(cli.score, "judge", lambda a, b: (True, ""))
    again = cli.repeat_run(CLAIMS, "openai", tmp_path, frozen)
    assert again.startswith("LOW, RUN AGAIN\n") and "| low_b |" in again and "- low_b: safe" in again
    with pytest.raises(ProviderError, match="no longer change"):
        cli.freeze(CLAIMS, "openai", tmp_path, frozen)


# --- the smoke test

def test_a_whole_smoke_run_works_through_both_apis_and_keeps_the_key_out_of_its_files(tmp_path, monkeypatch):
    monkeypatch.setattr(providers._Live, "allow", lambda self, url: (True, "ok"))
    monkeypatch.setattr(providers._Live, "fetch", lambda self, url: Page("text/plain", "record"))
    found = json.dumps({"checkable": True, "parts": [{"text": "t", "core": True, "basis": "official_record"}],
                        "candidates": [{"url": "https://a.example/1"}]})
    reading = json.dumps({"page_read": True, "official": True,
                          "parts": [{"i": 0, "verdict": "confirmed", "missing": []}]})
    for name, make in (("claude", lambda t, s: claude(t, s, input_tokens=9000)),
                       ("openai", lambda t, s: openai(t, ("search",) * s, tokens_in=9000))):
        p, _, _ = live(PROVIDERS[name], *[make(*x) for _ in range(12) for x in ((found, 2), (reading, 0))])
        rows = run(SMOKE, smoke.ARMS, p, tmp_path / name, smoke.LIMIT_USD, setup(CLAIMS, smoke.ARMS, p))
        s = smoke.summary(name, SMOKE, rows, smoke.finished(rows))
        assert (s.claims, s.problems, s.false_confirmations, s.wrong) == (6, (), 6, 8)
        assert s.cost_usd == 12 * D("0.056")
        assert rows[0]["sources"] == [{"url": "https://a.example/1", "outcome": "read", "facts": []}]
        assert all("sk-secret" not in f.read_text() for f in (tmp_path / name).iterdir())


def test_the_smoke_claims_are_a_mix_from_the_development_split():
    assert [i.id for i in SMOKE] == list(smoke.IDS)
    assert {i.label for i in SMOKE[:4]} == set(data.LABELS) and {i.lang for i in SMOKE[:4]} == {"en", "ko"}


def result(name, forecast=100, wrong=0, false=0, problems=()):
    return smoke.Smoke(name, 6, D(1), D(forecast), wrong, false, 0, problems)


@pytest.mark.parametrize("a,b,who", [
    (result("a", 79), result("b", 100), "a"),                          # clearly cheaper
    (result("a", 90, wrong=2), result("b", 100, wrong=1), "b"),        # close on cost: fewer wrong answers
    (result("a", 90), result("b", 100), None),                         # too close: a person decides
    (result("a", 50, wrong=2, false=2), result("b", 100), None),       # cheap but confirms false claims
    (result("a", 10, problems=("x",)), result("b", 100), "b"),
    (result("a", problems=("x",)), result("b", problems=("x",)), None)])
def test_the_choice_follows_the_rule_in_either_order(a, b, who):
    assert smoke.choose(a, b)[0] == smoke.choose(b, a)[0] == who


def test_problems_are_found():
    rows = [{"id": i.id, "arm": a.name, "verdict": "confirmed", "cost_usd": "0.60", "cost_is_measured": n > 0,
             "complete": n > 1} for n, i in enumerate(SMOKE[:3]) for a in smoke.ARMS]
    assert len(smoke.summary("a", SMOKE, rows, smoke.finished(rows)).problems) == 4
    silent = [r | {"verdict": "not_found"} for r in rows]
    assert smoke.summary("a", SMOKE, silent, smoke.finished(rows)).unsettled == 6
    assert smoke.finished(rows[:-1]) == {i.id for i in SMOKE[:2]}
    assert smoke.summary("a", SMOKE, [], set()).claims == 0
