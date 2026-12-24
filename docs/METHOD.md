# How the test works

The question: when is a cheaper check as safe as an expensive one?

Each claim is checked at low, medium and high search effort, and once from memory with no search. Search effort
is the model's reasoning effort while it looks for sources.
High effort runs twice, to show how much answers vary by chance. Everything else is the same:
the model, the prompts, the pages as plain text and the code that decides the verdict.

## What counts as safe

These rules were set before any test claim was run.

- **The main measure is false confirmations:** false claims that a setup calls supported.
- **High effort must earn its place as the yardstick.** If it confirms 10% or more of the false claims,
  that is the finding, and nothing is said about savings.
- **A cheaper setup is safe** if it costs at least 20% less and confirms at most one false claim that
  high effort does not. **Low and medium did better than this: neither confirmed any false claim.**
- **Low effort must pass twice,** because one run could pass by luck.
- **Only measured costs count.** Any cost in doubt counts against the saving.

The rules apply to all test claims together. The simple and the harder claims are also shown apart, because
an average could hide a difference. Each set alone is too small to carry a verdict.

## What keeps it honest

- **Faults were fixed on separate claims.** The 60 development claims were used for that, and their
  scores are not results. The test claims were not used.
- **The harder claims came later.** The checker made few mistakes on the first 40 development claims, so 58
  harder ones were added before any test claim was run.
- **The setup was frozen.** `benchmark/frozen.json` records the model, prompts, code and claims, and the
  commit is tagged `frozen-test-setup`. The test refuses to run on anything else.
- **Two safeguards came after the test.** An empty answer from the reader is now reported as unusable,
  not as a page that said nothing. A page that does not give the claim's own figure can no longer
  confirm that part. An empty answer never decided a verdict, and the figure rule changes none of
  the saved ones. The code that was tested is at the tag.
- **No claim is dropped or relabelled after the results are seen.** A label found to be wrong is
  reported beside them.

## The model

The test uses GPT-6.2 Sol with OpenAI's web search. In a trial of six development claims, it and
Claude Sonnet 5.6 did equally well, and it cost less. The code for that trial is in the tagged commit. Several other search services were ruled out
because their terms restrict storing or publishing results.

## Running it again

Without `--spend`, these commands only show what they would do. A stopped run carries on where it left off.
To test another model or your own claims, use [`leancite compare`](YOUR-MODELS.md) instead.

```sh
uv run leancite pilot openai --spend     # the 60 development claims
uv run leancite freeze openai            # record the setup that the test run must match
uv run leancite test openai --spend      # the 162 test claims
```
