# Results

**The cheapest setting was nearly as accurate as the most expensive, and none of the 74 false claims was
confirmed at any setting.** By the rules set beforehand, low and medium effort were as safe as high on claims
like these. Medium cost 37% less, and low 55 to 60% less.

**Searching settled more claims, each with a page to point to.** It cannot be credited with stopping false
confirmations, because the same model answering from memory confirmed none either.

The test ran on 23 and 24 December 2026 with GPT-6.2 Sol, on 162 claims kept aside for it.

| Setup | False claims confirmed | Right | Wrong | Undecided | Cost |
| --- | ---: | ---: | ---: | ---: | ---: |
| High, run 1 | 0 of 74 | 158 | 1 | 3 | $22.74 |
| High, run 2 | 0 of 74 | 159 | 1 | 2 | $20.95 |
| Medium | 0 of 74 | 159 | 0 | 3 | $14.38 |
| Low, run 1 | 0 of 74 | 155 | 1 | 6 | $9.02 |
| Low, run 2 | 0 of 74 | 156 | 1 | 5 | $10.18 |
| Memory, no search | 0 of 74 | 142 | 1 | 19 | $0.25 |

The simple and the harder claims, right answers only:

| Setup | Simple, of 124 | Harder, of 38 |
| --- | ---: | ---: |
| High, runs 1 and 2 | 124 and 124 | 34 and 35 |
| Medium | 124 | 35 |
| Low, runs 1 and 2 | 122 and 121 | 33 and 35 |
| Memory, no search | 110 | 32 |

`uv run leancite results` works these tables out again from every answer, in
[benchmark/results.csv](../benchmark/results.csv). It is free and offline.

## What this supports

- **Cheaper checks were safe, with room to spare.** The rule in [METHOD.md](METHOD.md) allowed one false
  confirmation more than high effort. Both runs of low and the one run of medium had none. Savings are
  measured against high's first run. Against its cheaper second run, medium saves 31% and low 51 to 57%.
- **Effort bought a few more settled answers.** Low left 5 or 6 claims undecided, and high 2 or 3.
- **Low first, then high, looks like the best value.** Sending only low's undecided claims on to high would have
  given 159 right for $10.52. This is worked out from the saved answers, not run on its own.
- **Searching helped where memory ran out.** Memory missed 20 claims. Every search run got 17 of them right.

## What it does not support

- **That the risk is zero.** With 0 of 74, the true share could still be as high as 5%. For the 18 harder false
  claims alone, it could be 18%.
- **That searching is needed to catch false claims.** These were mostly well-known records. Claims that
  a model does not already know would be a better test of that.
- **Anything about other models, or real posts.** One model was tested, on claims written for this benchmark.

The [benchmark's limitations](../benchmark/README.md#limitations) apply too.

## What went wrong

At least one search run missed 11 of the 162 claims. Most were left undecided. Two were marked wrong:

- **An outdated page counted as a disagreement.** Both high runs rejected a true claim that asteroid 2024 YR4 is
  expected to miss the Earth and the Moon. Every search run read NASA's 2026 update and an older NASA page from
  February 2025. Only in the high runs did the reader count the old page against the claim, and the checker treats
  official pages as equals, whatever their dates. Pages are read at the same effort in every setup, so this does not
  show that more searching hurts.
- **Two FDA pages disagree.** Both low runs rejected a true claim about what the recall record for a supplement says,
  because an FDA warning letter names one ingredient fewer. The labelling notes had recorded this before the test.

Among the undecided claims:

- **One has a flaw of its own.** "America's national debt has gone from under $27 trillion to over $40 trillion in six
  years" is true from one fiscal year-end to another. Counted back from the claim's date, it is not: the debt had
  already passed $27 trillion by December 2020. Leaving it undecided is defensible. It stays labelled supported
  and counts as a miss, because nothing is relabelled after the results.
- **Only a forecast was found.** In four checks of two claims on China's birth rate, the latest birth rate found was a UN
  projection. The rules do not let a projection decide.
- **The figures were there, but nothing was decided.** In one low check of the same subject, the reader had China's
  birth rate for both years and still gave no verdict.
- **Pages could not be read.** For a claim on Germany's and Japan's economies, the World Bank files that the search
  proposed refuse automated reading, and the checker respects that.

These faults are left as they were. Fixing them would need a new test on new claims.

## Cost

The test cost $77.52, both runs of low effort included. With every pilot and trial before it, the project spent $149.21.
