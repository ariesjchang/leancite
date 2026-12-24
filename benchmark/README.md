# Benchmark

222 short claims in two sets, 151 in English and 71 in Korean. The supported and refuted ones are settled by public
records. No fact is tested in both splits.

| Set | Supported | Refuted | Unverifiable | Development | Test |
| --- | ---: | ---: | ---: | ---: | ---: |
| Simple | 74 | 70 | 20 | 40 | 124 |
| Harder | 21 | 29 | 8 | 20 | 38 |

**The refuted claims are false on purpose.** Do not quote any claim without its label.

| File | Contents |
| --- | --- |
| `claims.jsonl` | The claims, each with its label, its set, the record behind it and what makes it hard |
| `labels.csv` | The label and note from the review of each claim |
| `results.csv` | Every answer in the test run: the verdict, its cost and the page that decided it |
| `SOURCES.md` | Reuse terms and credits |
| `LICENSE` | CC BY 4.0, for everything in this folder |
| `frozen.json` | The exact setup of the test run |

## How the claims were made

Claude Opus 5.6 drafted the claims from public records: the World Bank, SEC EDGAR, the US Treasury, USGS, the FDA, NASA,
the Federal Register and NHTSA.

**Simple claims** (21 December 2026) mostly name their source and state one fact. Refuted ones copy mistakes that writers
make, such as the right figure for the wrong year, or a report date given as a start date.

**Harder claims** (23 December 2026) are written the way a news item or a post would put them. They were written for this
benchmark, not collected from real posts. Each is hard in one main way:

| `trap` | Claims | What makes it hard |
| --- | ---: | --- |
| `outdated` | 15 | It was true once, or was widely reported, and the record has since changed |
| `several_facts` | 11 | Several facts in one sentence, and one may be wrong |
| `relative_wording` | 11 | "Nearly halved" or "more than a third": the checker must find two figures and compare them |
| `not_checkable` | 8 | A forecast, a judgement or a what-if about a real subject |
| `wrong_conclusion` | 7 | The facts are right and the conclusion drawn from them is not |
| `no_source_named` | 6 | One fact, with nothing to say where to look |

## How they were labelled

[Aries Chang](https://github.com/ariesjchang) labelled every claim against its linked record, in a sheet
that did not show the drafted labels. GPT Sol 6.2 Work and Claude Sonnet 5.6 then checked his labels, and arranged the
notes and their links.
The simple claims were finished on 22 December 2026 and the harder ones on 23 December.

No supported claim turned out to be refuted, or the reverse. Seven other drafts, five simple and two harder, were dropped
at this stage because their wording could be read in more than one way. None of them had been given to the checker.

## Limitations

- **Written, not collected.** Even the harder claims were made to be checked. Real posts are messier, so scores here may
  not carry over to them.
- **Well-known facts.** A model can answer many of the simple claims from memory, so the memory setup is always reported
  beside the others.
- **One labeller.** The labels are one person's, checked by two models. Claude drafted every claim. A model related to
  any of them may find the benchmark easier than another would.
- **Few sources.** US agencies supply most of the records.
- **Small test.** It has 74 refuted claims, 18 of them harder, so small differences between setups would not show.
- **A fixed date.** Agencies revise their data. Each claim is judged as of the date it was drafted.
