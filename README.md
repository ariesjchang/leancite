# leancite

Checks a factual claim against primary sources, one part at a time, and measures when a cheaper check is still safe.

**Status: no results yet.** The checker works. The test claims have not been run.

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
uv run leancite dry-run
```

The dry run sends all 222 benchmark claims through every setup with made-up answers. Its table shows that
the pipeline works, not how well any model does.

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

To use another model, pass your own `search(prompt)` and `read(prompt, page)`. Each returns an `Answer`.

## The benchmark

222 labelled claims, in English and Korean, compare low, medium and high search effort with answers
from memory. 164 are simple: most name their source and state one fact. The other 58 are harder: several
facts at once, no source named, loose wording, out-of-date news or a wrong conclusion. Some of the claims
are **deliberately false**; use them only with their labels.

- [benchmark/README.md](benchmark/README.md): how the claims were made and labelled, and their limitations
- [benchmark/SOURCES.md](benchmark/SOURCES.md): credits and reuse terms
- [docs/METHOD.md](docs/METHOD.md): how the test works, and the rules set before it

Without `--spend`, these commands only show what they would do. With it, they make paid calls up to the
limit shown, and a stopped run carries on where it left off.

```sh
uv run leancite pilot openai --spend     # the 60 development claims
uv run leancite freeze openai            # after a pilot: record the setup the test run must match
uv run leancite test openai --spend      # the 162 test claims
```

## How it was made

This is a personal project by Aries Chang, who architects its design and labels the benchmark.

AI models used:

- Claude Opus 5.6: assisted planning the architecture, implemented code and tests, and drafted claims.
- GPT Sol 6.2 Work, Claude Sonnet 5.6: reviewed labels and arranged the notes and links.
