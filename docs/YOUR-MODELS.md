# Compare your own models

`leancite compare` runs the same claims through low, medium and high search effort with one model, and shows what
each one got right, what it confirmed wrongly and what it cost. Bring your own model, your own claims, or both.

## 1. Choose a model

**OpenAI or Claude, as set up here.** Use the name `openai` or `claude`.

**Another OpenAI or Claude model.** Name it in a small file, with its prices so that costs come out right:

```python
# my_models.py
from decimal import Decimal as D
from leancite import Price
from leancite.providers import OpenAI

class Mine(OpenAI):
    model = "the-model-name"
    price = Price(input=D("0.50"), output=D("2.00"), cache_read=D("0.05"),   # US$ for a million tokens
                  cache_write=D("0.60"), cache_write_long=D("0.60"), search=D("0.01"))   # and for one search
```

**Any other provider.** Write one method, `_ask`, that calls your model and says what the call cost. Fetching pages,
robots.txt, retries and the spending limit are taken care of:

```python
from leancite import Answer, BaseProvider, Price

class Mine(BaseProvider):
    vendor, model, key_name = "Acme", "acme-large", "ACME_API_KEY"   # key_name: where your key is kept
    price = Price(...)                                               # used to reserve money before each call

    def _headers(self):
        return {"Authorization": f"Bearer {self._key}"}

    def _ask(self, prompt, effort, max_output, search):
        # effort is "low", "medium" or "high". search is True when the model must search the web.
        reply = self._post("https://api.acme.example/v1/answer", {"model": self.model, "prompt": prompt, ...})
        return Answer(text=..., cost_usd=..., model=..., input_tokens=..., output_tokens=..., searches=...)
```

- **`effort` can mean anything you like.** Map it to a setting, a number of searches, or three different models.
  Pages are always read at `"medium"`, so only the search changes.
- **Your model needs a way to search.** If it has none, run your own search when `search` is True and put the results
  in the prompt.
- **No separate price for cached input?** Set `cache_write` to the input price: it is used for the reservation.

## 2. Choose the claims

The benchmark's 222 claims are used unless you give your own. For those, write one JSON object on each line:

```json
{"id": "a1", "text": "Apple reported net income of $97 billion for fiscal 2023.", "label": "supported", "as_of": "2026-12-24"}
```

`id`, `text` and `label` are needed. The label is `supported`, `refuted` or `unverifiable`. `as_of` is the date to judge
the claim by. Include plenty of false claims: they are what shows whether a cheaper setup is safe.

## 3. Run it

```sh
uv run leancite compare my_models.py:Mine                                     # free: shows what it would do
uv run leancite compare my_models.py:Mine --limit 5 --spend                   # paid: stops at about US$5
uv run leancite compare my_models.py:Mine --claims my_claims.jsonl --spend    # your own claims
```

- **It stops at the limit,** and only claims that finished in every setup are scored. The same command with a higher
  `--limit` carries on from there.
- **`--quick`** leaves out the second high run and the memory setup, which cuts the cost by about a third.
- **Claims come in a mixed order,** so a small run still gets a spread of them.

For a guide to cost, all five setups came to about 42 cents a claim in the [published test](RESULTS.md).

## Reading the table

- **False confirmations** matter most: false claims that a setup called supported.
- **"Safe"** follows the rules in [METHOD.md](METHOD.md): at least 20% cheaper than high effort, with at most one more
  false confirmation. It needs about 50 false claims to mean much, and the report says so when there are fewer.
- **Run a setup twice before you rely on it.** Answers vary from run to run.
