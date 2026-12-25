from leancite import Part, PartReading, SourceReading, combine
from leancite.verdict import figures, settled


def src(url, *readings, official=False):
    return SourceReading(url, official=official, page_read=True, parts=tuple(readings))


def R(i, verdict, *missing, differs=None):
    return PartReading(i, verdict, missing, differs)


ONE = [Part("a")]


def test_silence_never_counts_against_a_claim():
    silent = src("https://gov.example/a", R(0, "not_addressed"), official=True)
    assert combine(ONE, [silent]).verdict == "not_found"
    assert combine(ONE, [silent, src("https://news.example/b", R(0, "confirmed"))]).verdict == "confirmed"


def test_an_official_record_outranks_a_report_in_either_order():
    official, report = src("https://gov.example/a", R(0, "differs", differs="x"), official=True), \
        src("https://news.example/b", R(0, "confirmed"))
    for order in ([official, report], [report, official]):
        got = combine(ONE, order)
        assert (got.verdict, got.url, got.official) == ("differs", "https://gov.example/a", False)


def test_an_official_page_that_states_a_part_incompletely_does_not_override_a_full_report():
    got = combine(ONE, [src("https://gov.example/a", R(0, "confirmed", "the memo"), official=True),
                        src("https://news.example/b", R(0, "confirmed"))])
    assert (got.verdict, got.url, got.official) == ("confirmed", "https://news.example/b", False)


def test_equal_pages_that_disagree_differ_and_say_so():
    got = combine(ONE, [src("https://a.example/", R(0, "confirmed"), official=True),
                        src("https://b.example/", R(0, "contradicted"), official=True)])
    assert got.verdict == "differs" and got.parts[0].conflict


def test_a_missing_detail_leaves_the_core_confirmed():
    parts = [Part("a"), Part("in September", core=False)]
    assert combine(parts, [src("https://a.example/", R(0, "confirmed"))]).verdict == "core_confirmed"
    assert combine(ONE, [src("https://a.example/", R(0, "confirmed", "2024"))]).verdict == "core_confirmed"


def test_a_page_without_the_claims_own_figure_confirms_nothing():
    claim = [Part("Apple's fiscal 2023 net income was $97.0 billion.")]
    for missing in ("the $97.0 billion figure", "97.0"):
        assert combine(claim, [src("https://a.example/", R(0, "confirmed", missing))]).verdict == "not_found"
    assert combine(claim, [src("https://a.example/", R(0, "confirmed", "fiscal 2023"))]).verdict == "core_confirmed"
    full = src("https://b.example/", R(0, "confirmed"))
    assert combine(claim, [src("https://a.example/", R(0, "confirmed", "97.0")), full]).verdict == "confirmed"


def test_dates_and_form_names_are_not_figures():
    assert figures("The 10-K filed on October 27, 2010 shows $8,235 million, up 14.6% from 2009") == {"8235", "14.6"}
    assert figures("2010년 10월 27일에 낸 10-K의 순이익은 61.2억 달러") == {"61.2"}
    assert figures("On 2026-12-23, 3 March and in Q3 2024, COVID-19 (코로나19)") == set()
    assert figures("2,010 cases by May 2020") == {"2010"}
    assert figures("signed in the 3rd quarter") == figures("3분기, 오후 3시") == set()


def test_a_length_of_time_is_a_figure_and_a_date_is_not():
    for text, n in (("45일 이내에", "45"), ("5년간 공급한다", "5"), ("30일 전에", "30"), ("10월 3일간", "3"),
                    ("3분기 연속", "3"), ("12개월 동안", "12"), ("within 45 days", "45")):
        assert figures(text) == {n}, text
    assert figures("2025년 10월 27일 오후 3시, 3월, 5 May and Sept. 30") == set()


def test_a_word_that_starts_like_a_month_hides_no_figure():
    assert figures("Margin 19%") == {"19"} and figures("12 Marriott hotels") == {"12"}


def test_a_rank_and_an_amount_in_yuan_are_figures():
    assert figures("시가총액 1위") == figures("No. 1 by value") == {"1"}
    assert figures("가격은 1,200위안") == {"1200"} and figures("환율은 7.2위안") == {"7.2"}
    assert figures("1,500일") == {"1500"}


def test_a_figure_written_against_the_word_before_it_is_still_a_figure():
    assert figures("약1,500명") == figures("약 1,500명") == figures("1,500명") == {"1500"}
    assert figures("9만1,500명") == figures("9만 1,500명") == {"91500"}
    assert figures("3조 500억원") == {"30500"} != figures("3,500억원")
    claim = [Part("종사자는 약1,500명이다")]
    assert combine(claim, [src("https://a.example/", R(0, "confirmed", "1,500명"))]).verdict == "not_found"


def test_an_amount_repeated_in_another_currency_is_not_the_claims_own_figure():
    assert figures("a $45 billion (59.4 trillion won) plant") == {"45"}
    assert not figures("약 1억 5,200만 달러(1억 4,000만 유로)") & figures("1억 4,000만 유로")
    assert figures("450억달러(59조4천억원) 규모") == {"450"}
    assert figures("net income ($97.0 billion) rose") == {"97.0"}          # in brackets, but the only amount given
    assert figures("매출(105억 달러)이 늘었다") == {"105"}


def test_another_amount_in_brackets_is_still_a_figure():
    assert figures("매출 105억 달러(영업이익 20억 달러)") == {"105", "20"}
    assert figures("revenue of $97 billion (up from $90 billion)") == {"97", "90"}
    assert figures("$45 billion ($40 billion)") == {"45", "40"}


def test_a_missing_core_part_is_incomplete_and_a_wrong_detail_differs():
    a = src("https://a.example/", R(0, "confirmed"))
    assert combine([Part("a"), Part("b")], [a]).verdict == "incomplete"
    detail = [Part("a"), Part("b", core=False)]
    assert combine(detail, [src("https://a.example/", R(0, "confirmed"), R(1, "contradicted"))]).verdict == "differs"


def test_only_a_core_part_can_contradict_the_claim():
    assert combine(ONE, [src("https://a.example/", R(0, "contradicted"))]).verdict == "contradicted"


def test_the_reason_separates_silence_from_pages_that_could_not_be_opened():
    got = combine(ONE, [SourceReading("https://a.example/", skipped="robots.txt disallows it"),
                        SourceReading("https://b.example/"), src("https://c.example/")])
    assert "robots.txt disallows it (1)" in got.reason and "could not be read (1)" in got.reason
    assert "silent on the claim (1)" in got.reason


def test_reading_stops_on_an_official_confirmation_and_never_on_a_disagreement():
    assert settled([src("https://g.example/", R(0, "confirmed"), official=True)], ONE)
    assert not settled([src("https://n.example/", R(0, "confirmed"))], ONE)
    assert settled([src("https://n.example/", R(0, "confirmed"))], [Part("a", basis="media_report")])
    assert not settled([src("https://g.example/", R(0, "contradicted"), official=True)], ONE)
