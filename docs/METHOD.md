# How the test works

The question: when is a cheaper check as safe as an expensive one?

Each claim is checked at low, medium and high search effort, and once from memory with no search.
High effort runs twice, to show how much answers vary by chance. Everything else is the same:
the model, the prompts, the pages as plain text and the code that decides the verdict.

## What counts as safe

These rules were set before any test claim was run.

- **The main measure is false confirmations:** false claims that a setup calls supported.
- **High effort must earn its place as the yardstick.** If it confirms 10% or more of the false claims,
  that is the finding, and nothing is said about savings.
- **A cheaper setup is safe** if it costs at least 20% less and confirms at most one false claim that
  high effort does not.
- **Low effort must pass twice,** because one run could pass by luck.
- **Only measured costs count.** Any cost in doubt counts against the saving.

## What keeps it honest

- **Faults were fixed on separate claims.** The 40 development claims were used for that, and their
  scores are not results. The test claims were not used.
- **The setup is frozen.** `benchmark/frozen.json` records the model, prompts, code and claims.
  The test refuses to run on anything else.
- **No claim is dropped or relabelled after the results are seen.** A label found to be wrong is
  reported beside them.

## The model

The test uses GPT-6.2 Sol with OpenAI's web search. In a trial of six development claims, it and
Claude Sonnet 5.6 did equally well, and it cost less. Several other search services were ruled out
because their terms restrict storing or publishing results.
