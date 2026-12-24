import csv
import json
import re
from decimal import Decimal as D
from pathlib import Path

import pytest

from leancite import Answer, cli
from leancite.bench import data, score
from leancite.bench.run import ARMS, Arm, require_frozen, run, setup
from leancite.bench.scripted import UNSETTLED, WRONGLY_CONFIRMS, Scripted
from leancite.bench.spend import Ledger, LimitReached

BENCH = Path(__file__).parents[1] / "benchmark"
CLAIMS = BENCH / "claims.jsonl"
ITEMS = data.load(CLAIMS)
RAW = [json.loads(x) for x in CLAIMS.read_text(encoding="utf-8").splitlines()]


def rows_for(tmp_path, items=ITEMS, arms=ARMS, limit=D(1000)):
    p = Scripted(items)
    return run(items, arms, p, tmp_path, limit, setup(CLAIMS, arms, p)), p


# --- the data

def test_the_labels_match_the_review_and_no_record_is_in_both_splits():
    review = {r["id"]: r["review_label"] for r in csv.DictReader((BENCH / "labels.csv").open(encoding="utf-8"))}
    assert all(review[i.id] == i.label for i in ITEMS) and len(review) == len(ITEMS) == 222
    groups = {}
    for r in RAW:
        groups.setdefault(r["group"], set()).add(r["split"])
    assert all(len(s) == 1 for s in groups.values())


def test_every_numeric_label_follows_from_the_record():
    n = 0
    for r in RAW:
        if r["claimed_value"] is None:
            continue
        n += 1
        step = D(1).scaleb(-r["decimals"])
        same = D(str(r["record_value"])).quantize(step, "ROUND_HALF_UP") == D(str(r["claimed_value"])).quantize(step)
        assert same == (r["label"] == "supported"), r["text"]
    assert n == 65


# --- the run

def test_the_dry_run_scores_exactly_what_was_scripted(tmp_path):
    rows, _ = rows_for(tmp_path)
    for arm in ("high_a", "high_b", "medium", "low"):
        s, effort = score.score(ITEMS, rows, arm), arm.split("_")[0]
        assert len(s.false_confirmations) == WRONGLY_CONFIRMS[effort] and s.unsettled == UNSETTLED[effort]
        assert s.wrong == WRONGLY_CONFIRMS[effort] and s.right + s.wrong + s.unsettled == 222
    assert score.score(ITEMS, rows, "memory").unsettled == 222
    assert score.score(ITEMS, rows, "low").cost_usd == D("0.04") * 222 + D("0.01") * 194


def test_a_provider_is_never_shown_the_answer(tmp_path):
    _, p = rows_for(tmp_path)
    by_text = {r["text"]: r for r in RAW}
    for prompt in p.prompts:
        r = by_text[re.search(r"^Claim: (.*)$", prompt, re.MULTILINE)[1]]
        assert r["why"] not in prompt.replace(r["text"], "") and r["id"] not in prompt.replace(f"/{r['id']}", "")
        assert not r["primary_url"] or r["primary_url"] not in prompt


def test_a_stopped_run_carries_on_without_repeating_or_losing_a_claim(tmp_path):
    items, arms = ITEMS[:6], ARMS[2:4]
    with pytest.raises(LimitReached):
        rows_for(tmp_path, items, arms, D("0.40"))
    before = (tmp_path / "results.jsonl").read_text().splitlines()
    rows, _ = rows_for(tmp_path, items, arms)
    assert 0 < len(before) < 12 == len(rows) == len({(r["arm"], r["id"]) for r in rows})
    assert (tmp_path / "results.jsonl").read_text().splitlines()[: len(before)] == before


def test_a_run_refuses_another_setup_and_the_test_split_needs_a_frozen_one(tmp_path):
    rows_for(tmp_path / "run", ITEMS[:1])
    with pytest.raises(ValueError, match="another setup"):
        rows_for(tmp_path / "run", ITEMS[:1], ARMS[:1])
    spec, frozen = setup(CLAIMS, ARMS, Scripted([])), tmp_path / "frozen.json"
    with pytest.raises(ValueError, match="frozen"):
        require_frozen(frozen, spec)
    frozen.write_text(json.dumps(spec))
    require_frozen(frozen, spec)
    for part in ("prompts", "code"):
        with pytest.raises(ValueError, match="frozen"):
            require_frozen(frozen, spec | {part: "edited"})


# --- the money

def test_the_limit_stops_a_call_before_it_is_made(tmp_path):
    made, led = [], Ledger(tmp_path / "c.jsonl", D("0.25"))

    def pay():
        made.append(1)
        return Answer("", D("0.10"))
    led.call("a", D("0.10"), pay)
    led.call("b", D("0.10"), pay)
    with pytest.raises(LimitReached):
        led.call("c", D("0.10"), pay)
    assert len(made) == 2 and led.committed == D("0.20")


def test_an_interrupted_call_still_counts_after_a_restart(tmp_path):
    def crash():
        raise ConnectionError
    with pytest.raises(ConnectionError):
        Ledger(tmp_path / "c.jsonl", D(1)).call("a", D("0.70"), crash)
    again = Ledger(tmp_path / "c.jsonl", D(1))
    assert again.committed == D("0.70")
    with pytest.raises(LimitReached):
        again.call("b", D("0.40"), lambda: Answer(""))


def test_a_call_dearer_than_its_worst_case_stops_the_run(tmp_path):
    with pytest.raises(LimitReached, match="more than"):
        Ledger(tmp_path / "c.jsonl", D(1)).call("a", D("0.01"), lambda: Answer("", D("0.02")))


# --- the scoring

def S(arm, wrong, cost, measured=True, refuted=56):
    return score.Score(arm, 124, refuted, frozenset(wrong), 100, 0, 24, D(cost), measured)


def test_a_claim_with_no_answer_stays_in_the_denominator():
    s = score.score(ITEMS, [], "high_a")
    assert (s.claims, s.unsettled, s.cost_is_measured) == (222, 222, False)


def test_safe_needs_a_measured_saving_and_at_most_one_new_false_confirmation():
    deep = S("high_a", "ab", "10")
    assert score.judge(S("low", "abc", "8"), deep)[0] is True
    assert score.judge(S("low", "cd", "1"), deep)[0] is False              # as many as deep, but two are new
    assert score.judge(S("low", "ab", "8.01"), deep)[0] is False
    assert score.judge(S("low", "ab", "1", measured=False), deep)[0] is None
    assert score.judge(S("low", "", "1"), S("high_a", "abcdef", "10"))[0] is None     # 6 of 56 is over 10%


def test_a_cost_that_is_unsure_counts_against_the_saving():
    deep = score.Score("high_a", 124, 56, frozenset(), 100, 0, 24, D(10), True, D("0.10"))
    assert score.judge(S("low", "", "7.92"), deep)[0] is True and score.judge(S("low", "", "7.95"), deep)[0] is False


def test_a_cascade_pays_for_both_checks_when_it_escalates():
    def row(i, arm, verdict, cost):
        return {"id": i, "arm": arm, "verdict": verdict, "cost_usd": cost, "cost_is_measured": True}
    rows = [row("a", "low", "confirmed", "1"), row("a", "high_a", "differs", "3"),
            row("b", "low", "not_found", "1"), row("b", "high_a", "differs", "3")]
    got = {r["id"]: (r["verdict"], r["cost_usd"]) for r in score.cascade(rows, "low", "high_a", ("supported",), "x")}
    assert got == {"a": ("confirmed", "1"), "b": ("differs", "4")}


def test_the_two_sets_are_also_shown_apart(tmp_path):
    rows, _ = rows_for(tmp_path)
    text = score.report(ITEMS, rows, "x")
    assert "Simple claims (164, 70 refuted)" in text and "Harder claims (58, 29 refuted)" in text
    parts = [score.score([i for i in ITEMS if i.set == k], rows, "low") for k in data.SETS]
    whole = score.score(ITEMS, rows, "low")
    assert sum(p.right for p in parts) == whole.right and sum(p.cost_usd for p in parts) == whole.cost_usd
    assert "Harder" not in score.report([i for i in ITEMS if i.set == "simple"], rows, "x")


def test_intervals():
    lo, hi = score.wilson(6, 40)
    assert (round(lo, 3), round(hi, 3)) == (0.071, 0.291) and score.wilson(0, 0) == (0.0, 1.0)
    assert score.mcnemar(0, 6) == pytest.approx(0.03125) and score.mcnemar(0, 0) == 1.0


def test_an_unreported_search_count_makes_the_cost_an_assumption(tmp_path):
    class Silent(Scripted):
        def search(self, prompt, effort):
            a = super().search(prompt, effort)
            return Answer(a.text, a.cost_usd, a.model, searches=None)
    arms, p = (Arm("high_a", "high"),), Silent(ITEMS[:3])
    rows = run(ITEMS[:3], arms, p, tmp_path, D(9), setup(CLAIMS, arms, p))
    assert not score.score(ITEMS[:3], rows, "high_a").cost_is_measured and rows[0]["searches"] is None


def test_no_setup_is_called_safe_on_too_few_false_claims():
    items = [i for i in ITEMS if i.label == "refuted"][:3]
    rows = [{"id": i.id, "arm": arm, "verdict": "differs", "cost_usd": cost, "cost_is_measured": True}
            for i in items for arm, cost in (("high_a", "0.10"), ("medium", "0.05"))]
    assert "- medium: safe" in score.report(items, rows, "x")
    assert "- medium: cannot say" in score.report(items, rows, "x", 50)


def test_the_published_tables_follow_from_the_published_answers():
    text = cli.results(CLAIMS, BENCH / "results.csv")
    page = (BENCH.parent / "docs" / "RESULTS.md").read_text(encoding="utf-8")
    names = {"high_a": "High, run 1", "high_b": "High, run 2", "medium": "Medium", "low": "Low, run 1",
             "low_b": "Low, run 2", "memory": "Memory, no search"}
    whole = text.split("Simple claims")[0]
    for arm, name in names.items():
        cells = [c.strip() for c in next(x for x in whole.splitlines() if x.startswith(f"| {arm} |")).split("|")[2:-1]]
        cost = cells[4].split(" ")[0]
        assert f"| {name} | {cells[0].split(' (')[0]} | {cells[1]} | {cells[2]} | {cells[3]} | {cost} |" in page
    assert whole.count("safe: saves") == 5 and "not safe: saves 19%" in whole
