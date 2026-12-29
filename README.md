# leancite

Higher reasoning effort costs more, but isn't always more accurate. leancite checks factual claims at low,
medium and high effort and compares the accuracy, mistakes and cost of each, so you can choose the cheapest
setting that is still reliable.

Every claim is checked against primary sources, such as company filings, official statistics and regulators'
records. leancite splits the claim into parts, reads the records and shows which page settled each part.
When the evidence isn't there, it says so instead of guessing.

Results from 162 test claims in English and Korean:

- **No false claim was confirmed.** 74 of the claims were false, and none got through at any setting.
- **The cheapest setting was nearly as accurate as the most expensive.** Low effort got 96% right for about
  6 cents a claim. High effort got 98% right for 13 to 14 cents.
- **Searching settled more claims than memory.** Without searching, the same model got 88% right, left 19 claims
  undecided and had no sources to show.

| Reasoning effort | Right, of 162 | Undecided | Wrong | False claims confirmed | Cost per claim |
| --- | ---: | ---: | ---: | ---: | ---: |
| High, two runs | 158 and 159 | 3 and 2 | 1 and 1 | 0 | $0.14 and $0.13 |
| Medium | 159 | 3 | 0 | 0 | $0.09 |
| Low, two runs | 155 and 156 | 6 and 5 | 1 and 1 | 0 | $0.06 |
| Memory only, no search | 142 | 19 | 1 | 0 | under $0.01 |

Effort here is the model's reasoning effort while it searches. Pages are read at the same effort throughout.
Memory confirmed no false claims either, so this test does not show that searching is what stops them.
[The full results](docs/RESULTS.md) cover what the test can and cannot show, and what went wrong.

## How it works

1. A search model splits the claim into parts and proposes the records that would settle them.
2. Each page is fetched, if the site's robots.txt allows it. A reader model compares it with every part.
   Of a long page, it sees the start and the passages that matter.
3. When a claim compares figures from separate pages, such as two years' reports, one more call compares
   what those pages state.
4. Ordinary code combines the parts into a verdict.

The verdict rules are in `src/leancite/verdict.py`:

- A page that does not mention something never counts against it.
- An official record outranks other pages only where it addresses that part in full.
- Pages of equal rank that disagree give `differs`, never a silent choice.
- A page that does not give the claim's own figure cannot confirm that part.
- "Nothing says so" and "nothing could be opened" are reported as different reasons.

Other rules are in the reader's prompt, so they depend on the model following them:

- A figure that matches after rounding is the same figure.
- A page about one subject does not contradict a wider claim, and a list that includes the subject confirms it.
- A forecast never decides what happened, whether it matches the claim or not.
- When a claim says what a named body's data show, only that body's record can decide it.

## Try it

You need [uv](https://docs.astral.sh/uv/). These commands are free: they use no key and call no model.

```sh
uv sync
uv run pytest
uv run leancite results
uv run leancite dry-run
```

`results` works out the published tables again from the saved answers. The dry run sends all 222 benchmark
claims through every setup with made-up answers, so it shows that the pipeline works, not how well any model does.

## Check a claim

This makes **paid** calls with your own key. Set `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY` to use `Claude`
instead of `OpenAI`. Optionally, set `LEANCITE_CONTACT` to an email address too: it is sent to the sites
that are read, and SEC.gov asks for one.

```python
from leancite import Claim, check
from leancite.providers import OpenAI

p = OpenAI()
result = check(Claim("..."), lambda q: p.search(q, "low"), p.read, p.fetch, p.allow)
print(result.verdict, result.url)
```

| Verdict | Meaning |
| --- | --- |
| `confirmed` | Every part is stated by a page |
| `core_confirmed` | The main parts are stated, but a detail was not found |
| `incomplete` | Some parts are stated, and a main part was found nowhere |
| `differs` | A page gives another figure, date, scope or actor, or pages of equal rank disagree |
| `contradicted` | A page says that it did not happen or is not so |
| `not_found` | No page that could be read speaks to the claim |
| `not_checkable` | No record could settle it, as with a forecast or an opinion |

leancite judges records; how they are found is up to you. To use another model or data source, pass your own
`search(prompt)`, `read(prompt, page)` and `fetch(url)`. The first two return an `Answer`, and `fetch` a `Page`.

## Compare your own models

Find the cheapest reasoning effort that is reliable enough for your model and your claims:

```sh
uv run leancite compare openai                                # free: shows what it would do
uv run leancite compare openai --limit 5 --spend              # paid: stops at about US$5
uv run leancite compare my_models.py:Mine --claims my_claims.jsonl --spend
```

It runs the same claims at low, medium and high effort and shows what each got right, confirmed wrongly and cost.
[docs/YOUR-MODELS.md](docs/YOUR-MODELS.md) explains how to add another model or provider, and how to write your claims.

## The benchmark

222 labelled claims, in English and Korean. 164 are simple: most name their source and state one fact.
The other 58 are harder: several facts at once, no source named, loose wording, out-of-date news or a
wrong conclusion. Some of the claims are **deliberately false**; use them only with their labels.

- [benchmark/README.md](benchmark/README.md): how the claims were made and labelled, and their limitations
- [benchmark/SOURCES.md](benchmark/SOURCES.md): credits and reuse terms
- [docs/METHOD.md](docs/METHOD.md): how the test works, and the rules set before it
- [docs/RESULTS.md](docs/RESULTS.md): what the test found

## How it was made

This is a personal project by [Aries Chang](https://ariesjchang.com), who architects its design and
labels the benchmark. The [leancite case study](https://ariesjchang.com/projects/leancite) explains the test and its results.

AI models used:

- Claude Opus 5.6: assisted planning the architecture, implemented code and tests, and drafted claims.
- GPT Sol 6.2 Work, Claude Sonnet 5.6: reviewed labels and arranged the notes and links.

## Licence

- **Code and documentation:** [MIT](LICENSE).
- **The benchmark**, everything in `benchmark/`: [CC BY 4.0](benchmark/LICENSE). Credit "leancite benchmark by Aries Chang"
  with a link to this repository, and say if you changed anything.

The facts come from public records, which keep [their own terms](benchmark/SOURCES.md).
