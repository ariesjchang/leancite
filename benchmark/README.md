# Benchmark

164 short claims whose answers are on public record: 74 supported, 70 refuted, 20 unverifiable. 112 are in English and
52 in Korean. The development split has 40 claims and the test split 124; no source record appears in both.

**The refuted claims are false on purpose.** Do not quote any claim without its label.

| File | Contents |
| --- | --- |
| `claims.jsonl` | The claims, each with its label, the record behind it and the kind of error used |
| `labels.csv` | The label and note from the review of each claim |
| `SOURCES.md` | Reuse terms and credits |
| `frozen.json` | The exact setup that the test run must match |

## How the claims were made

Claude Opus 5.6 drafted the claims on 21 December 2026 from public records: the World Bank, SEC EDGAR, the US Treasury,
USGS, the FDA, NASA JPL, the Federal Register and NHTSA. Refuted claims copy mistakes that writers make, such as the
right figure for the wrong year, or a report date given as a start date.

## How they were labelled

Aries Chang labelled every claim against its linked record, in a sheet that did not show the drafted labels. GPT Sol 6.2
Work and Claude Sonnet 5.6 then checked his labels, and arranged the notes and their links. The work was finished on
22 December 2026.

No label was reversed. Five other drafts were dropped at this stage, before any model was tested, because their wording
could be read in more than one way.

## Limitations

- **Simple claims.** Most name their source and state one fact. Scores here do not show how the checker does on claims
  with several parts, no named source or loose wording.
- **Well-known facts.** A model can answer many of these claims from memory, so the memory setup is always reported
  beside the others.
- **One labeller.** The labels are one person's, checked by two models. A model related to either may find the benchmark
  easier than another would.
- **Few sources.** US agencies supply most of the records.
- **Small test split.** With 56 refuted claims, only large differences between setups can be seen.
- **A fixed date.** Agencies revise their data. Each claim is judged as of 21 December 2026.
