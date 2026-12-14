# Slice 12: Settle the cost bar and how cost is measured

## Goal
Write down the cost bar (40%), the reason for it, and exactly how cost is measured, and get it merged before any pilot or main run. `summarize.py` then prices every system from the committed list prices, shows cost per 1,000 queries and per 1,000 correct answers, and prints a plain recommendation: switch, keep 120B, or not decided yet. This is for the person making the call, and for anyone who later asks whether the bar was moved to fit the results.

## Scope
In scope: `criteria.py`, `config.py`, `llm_client.py` (`ChatResult`, `chat`), `eval_runner.py` (the `tokens` field of a row), `summarize.py`, `tests/fakes.py` (an optional `usage` argument, added without changing the default), the new `tests/test_cost.py`, `README.md`, `report/layout.py`, the rebuilt `LLM_Evaluation_Report.docx`, `docs/wiki/Slice-12-Cost-Bar.md` and `docs/wiki/Home.md`.

Out of scope:
- A weekly CI price check. Groq has no pricing API. The pricing page renders its numbers with JavaScript: a plain fetch of https://groq.com/pricing on 2026-12-13 returned no prices at all. A scraper would break silently whenever the page changes. Instead, the prices carry a date and a link, and every cost result says which date it used.
- Judge (scorer) tokens. They are a cost of running the eval, not of serving customers.
- Groq's 50% prompt-cache discount on cached input tokens (https://console.groq.com/docs/prompt-caching). It depends on live traffic, not on the model. All input tokens are priced at the full list price for both models.
- New systems. In particular, no gpt-oss-20b high-effort system is added (see Open questions).
- `DATASET.md`, which says nothing about cost, and `report/charts.py`, whose figure 5 already reads "Groq list prices, 12 December 2026".

## Findings that shape the design
1. **Reasoning tokens are already inside `completion_tokens`.** Groq's Python SDK (`groq/types/completion_usage.py`) defines `CompletionUsage.completion_tokens_details: CompletionTokensDetails | None`, documented as a breakdown of completion tokens, with `reasoning_tokens: int` ("Number of tokens used for reasoning (for reasoning models)"). This follows OpenAI's convention, where `reasoning_tokens` is part of `completion_tokens`. Groq's reasoning docs (https://console.groq.com/docs/reasoning) also say that reasoning "is part of the token output". So **cost = prompt tokens x input price + completion tokens x output price**, and reasoning tokens are never added on top. They are recorded only so they can be shown. Neither page says so outright, which is why Req 13 adds a warning for the impossible case `reasoning > completion`. One community report says Groq's Responses API returned `reasoning_tokens: 0` for gpt-oss-120b, so zero or missing values are shown as reported and never estimated.
2. **What is stored today.** `llm_client.chat` keeps `usage.prompt_tokens` and `usage.completion_tokens` in `ChatResult`. `eval_runner` writes `row["tokens"] = {"prompt", "completion"}`. The `AnswerCache` stores `asdict(ChatResult)`, so cached rows keep their original token counts. The cache key does not depend on `ChatResult`, so adding a field changes no keys.
3. **`tests/test_harness.py:252`** asserts `row["tokens"] == {"prompt": 10, "completion": 5}` with the default `FakeGroq`. So the new `reasoning` key is written **only when the API reports it**, and that test stays unchanged.
4. **Reasoning-effort variants in `systems.py`.** Only `gptoss120b-high` changes the effort. `gptoss20b-minimal` uses a minimal *prompt* and runs at the default effort, `"low"`, from `config.MODEL_PARAMS`, as does the candidate. Groq's gpt-oss models accept `low`, `medium` and `high`. Cost is computed per system id, so any effort variant gets its own cost and its own pass or fail on the cost bar.
5. **Where 49% comes from.** With equal token counts, 20B saves 1 - 0.17/0.33 = 48.5% on input and 1 - 0.36/0.71 = 49.3% on output, so between 48.5% and 49.3% per query. The candidate's few-shot prompt adds input tokens, so its real saving is likely lower. Fewer output tokens could push it higher. The user's README line is therefore lightly edited to "with the same number of tokens".

## Requirements
1. **The bar and its reason.** `criteria.BARS["cost_cut_min"] == 0.40`. The comment next to it gives the reason: a week of engineering and re-testing, plus the risk of worse answers, is not worth it for a customer-facing assistant below a 40% saving, and at list prices with equal tokens the switch saves about 49%. The comment no longer mentions `prices.json`.
2. **The decision rule in `criteria.py`.** The module docstring states the three outcomes of Req 10. Two new tuples define them:
   - `QUALITY_BARS`: every key of `BARS` except `cost_cut_min`. These are `quality_max_drop`, `slice_max_drop`, `confident_wrong_max`, `p95_latency_ms_max`, `stability_spread_max`, `judge_kappa_min` and `judge_bias_max`.
   - `MUST_MEASURE = ("quality_max_drop", "slice_max_drop", "confident_wrong_max")`: the quality bars an experiment must answer before any recommendation is made.
3. **Committed prices.** `config.py` adds:
   - `PRICES_AS_OF = "2026-12-12"`
   - `PRICES_URL = "https://groq.com/pricing"`
   - `PRICES = {"openai/gpt-oss-20b": {"input": 0.17, "output": 0.36}, "openai/gpt-oss-120b": {"input": 0.33, "output": 0.71}}`, in USD per 1M tokens.

   A comment says these are list prices with no cache or batch discount, and that they are re-checked by hand before a run. No other model gets a price: never invent one.
4. **Recording reasoning tokens.** `ChatResult` gains `reasoning_tokens: int | None = None`. `chat` sets it from `usage.completion_tokens_details.reasoning_tokens` when both exist, and to `None` otherwise. It sets `completion_tokens` exactly as before. A cache file written before this slice has no `reasoning_tokens` field and loads with `None`. `cache_key` and its inputs are unchanged.
5. **The row field.** `eval_runner` writes `tokens = {"prompt": p, "completion": c}`, and adds `"reasoning": r` only when `r is not None`. A missing `reasoning` key means "not reported". This covers old rows, old cache entries and API replies without the details. Cost never depends on that key.
6. **Cost per 1,000 queries.** For each system with a price for its model, `summarize.py` computes `1000 x (mean prompt tokens x input + mean completion tokens x output) / 1e6`. The means are taken over all rows of all runs that have token counts:
   - Cached rows count at their recorded tokens.
   - Rows without token counts are left out and counted: model errors, and the fixed answers of the floor and shuffled baselines.
   - Every run of an experiment has the same items, so the pooled mean equals the average of the per-run costs.

   The per-run costs are reported as well. Systems with no price, or with no rows that have tokens, get `None`, shown as `-`.
7. **Committed prices decide; the override is a sensitivity check.** (Revised after verification to match Open question 5.) The cost table, every `cost` block, the "Cost cut vs reference" criterion, the "Decision rule" line and `recommend()` always use `config.PRICES`. `--prices FILE` is kept as an optional sensitivity tool: it reads the same JSON shape and adds a separate section, `## Sensitivity (prices from FILE)`, with each system's cost per 1k queries and cut vs reference under those prices, marked as not affecting the decision. `summary.json` always has `"prices": {"source": "config", "as_of": PRICES_AS_OF, "url": PRICES_URL, "table": config.PRICES}`, and gains `"sensitivity": {"source": <file path>, "table": <override>, "affects_decision": false, "systems": {sid: {"per_1k", "cut_vs_reference"}}}` only when an override is given. An explicit dict passed as `summarize(folder, prices)` behaves like a file, with source `"argument"`.
8. **Per-system cost bar.** For every priced system other than `criteria.REFERENCE`, the summary reports `cut_vs_reference = 1 - cost/cost_ref` and `meets_cost_bar = cut >= cost_cut_min`. Both are `None` when either cost is missing. So a high-effort 20B system can fail the cost bar while the low-effort one passes. The formal criterion row "Cost cut vs reference" stays the candidate's.
9. **Cost per correct answer.** For each priced system, `per_1k_correct = per_1k / pass_rate`, which is `None` when the pass rate is 0. It is shown for information only: no criterion row, no `met` value, and it plays no part in the recommendation.
10. **The recommendation.** Every criterion row gets a `bar_key`: the `BARS` key it checks, or `None` for the paired-test row. `recommend(crit, stats, prices, split)` returns `{"decision": "switch" | "keep" | "undecided", "reason": "quality" | "cost" | "missing" | None, "text": str, "to_confirm": [criterion names]}`. The rules are applied in this order:
    1. Any row whose `bar_key` is in `QUALITY_BARS` has `met is False`: **keep**, with reason `quality`. The text names the missed bars and says the cost saving does not change the answer: "Keep gpt-oss-120b whatever the saving."
    2. The reference or candidate is missing, a `MUST_MEASURE` row is `None`, or the cost cut is `None`: **undecided**, with reason `missing`. The text lists what was not measured.
    3. Cut >= `cost_cut_min`: **switch**. The text says to switch to the candidate's model, gives the saving and the bar, and ends with "Still to confirm before acting: ..." listing every `QUALITY_BARS` row whose `met` is `None`. This always includes the two judge bars from the agreement study, and also latency or stability when they are not measured. Those names are stored in `to_confirm`.
    4. Otherwise: **keep**, with reason `cost`. The text gives the saving, the bar, and how much shorter the candidate's answers would need to be (Req 11).

    This is consistent with "every bar must pass". Cost is one of the bars, and a switch is only final once the bars listed in `to_confirm` pass too. When the manifest records a `split` and it is not `"test"`, the text starts with "Provisional (split: <split>, not the test set): ". The existing "Decision rule: the candidate ..." line in `render` stays as it is.
11. **How much shorter.** `needed_output_cut(ref, cand, prices, bar)`:
    - The target cost per query is `(1 - bar) x ref_cost_per_query`.
    - The output tokens needed are `out_needed = (target - mean_in x p_in / 1e6) / (p_out / 1e6)`.
    - The function returns `1 - out_needed / mean_out`.
    - When `out_needed <= 0` it returns `None`, and the text says shorter answers alone cannot reach the bar, because the candidate's input tokens already cost more than the target.

    The recommendation states the shortening as a percentage with one decimal, together with the mean output tokens now and needed, rounded to whole tokens, and notes that reasoning is included.
12. **The cost section in `render`.** It adds a section headed `## Cost (<source description>)`, placed after the ranked table, with this table:

    | System | Model | Effort | Mean input tokens | Mean output tokens (incl. reasoning) | Mean reasoning tokens | Cost per 1k queries | Per run | Cut vs reference | Meets 40% bar | Cost per 1k correct answers |

    - Effort is the run config's `reasoning_effort` if set, otherwise `llm_client.model_params(model).get("reasoning_effort")`, and `-` for baselines.
    - Mean reasoning tokens is averaged over the rows that report them, and is `-` if none do.
    - The bar column header uses the current bar value.
    - The recommendation line follows the success-criteria table as `Recommendation: <text>`.
    - `summary.json` gains a `cost` block per system (`per_1k`, `per_run`, `per_1k_correct`, `cut_vs_reference`, `meets_cost_bar`, `mean_reasoning`, `rows_without_tokens`) and a top-level `recommendation`.
13. **The limitations line and the token warning.** Below the cost table, the output says: "Cost uses Groq list prices as of <date> (<url>), in USD per 1M tokens, with no cache discount. Prices change, so this cost result holds for those prices only." With an override, the sensitivity section says its prices do not change the cost criterion, the decision rule or the recommendation. If any priced row has `reasoning > completion`, the output adds a warning: "Warning: N rows report more reasoning tokens than completion tokens. Cost counts completion tokens only and may be too low."
14. **Process.** The README states that the 40% bar and the cost method were merged before any pilot or main run, and that the evidence is the merge commit's timestamp, which comes earlier than every `runs/*/manifest.json`. This slice runs no experiment.
15. **README.**
    - The success criteria table's cost cell says "cost cut of 40% or more".
    - A short "Why 40%" paragraph uses: "Switching models costs a week of engineering and re-testing, plus the risk of worse answers. Below a 40% saving, that isn't worth it for a customer-facing assistant. At list prices, with the same number of tokens, the switch saves about 49%."
    - A "How cost is measured" list covers the dated prices in `config.py`, input plus output tokens as reported (reasoning is inside output), cost per 1,000 test queries averaged over 3 runs, per system, cost per correct answer for information only, and no judge tokens or cache discount.
    - The decision rule is rewritten as the three outcomes.
    - The Limitations section gets the prices sentence and the reason there is no price check in CI.
    - "How to run" drops the `prices.json` instructions and says `--prices` is optional.
    - Req 14 is included.
16. **Word report.** `report/layout.py` changes as follows, and `LLM_Evaluation_Report.docx` is rebuilt with `python3 report/build_report.py`:
    - In-brief callout: the "49% against a 50% bar" sentence is replaced. Only latency needs watching, and the cost bar was settled at 40% before any run.
    - Bars table: the Cost row reads "At least 40% cheaper", with status "Pending".
    - Cost section: the 40% bar and its reason, how cost is measured, cost per correct answer, and the three-outcome rule with the shortening figure.
    - The "Decide before the main run" callout becomes "Settled before the main run" in the default tone. It says the bar changed from 50% to 40% with a written reason before any test-set result, and that the merge timestamp shows it.
    - Limitations: a bullet on prices.
    - Next steps: "Settle the cost bar and confirm the latency bar." becomes "Confirm the latency bar."
    - "How it is built": "twelve" becomes "thirteen", and the unit test count is updated to the new total.
17. **Wiki.** `docs/wiki/Slice-12-Cost-Bar.md` follows the format of `Slice-11-Rate-Limits.md`: a title line, an intro, "## What changed", "## Acceptance criteria" (a table naming every `test_a*` test in `tests/test_cost.py`) and "## Open points". It records the reasoning-token finding. `Home.md` adds `- Slice 12: [[Settle the cost bar|Slice-12-Cost-Bar]] (...)`. The page name matches `scripts/sync_wiki.py`'s `^Slice-(\d+)-[\w-]+\.md$` and the branch number 12.

## Acceptance criteria
All tests are offline, in the new file `tests/test_cost.py`. They use `tests.fakes.FakeGroq` for client tests. For summary tests, a helper writes `manifest.json` and result files directly into a temp folder: rows with chosen `tokens`, `score_result.passed` and `slice`, run configs with `model` and `reasoning_effort`, and any system ids. The token numbers below give round results: reference at 1,000 input and 1,000 output tokens costs $1.04 per 1k queries. The candidate at 1,000 and 1,000 costs $0.53, a 49.0% cut. At 2,000 input and 1,000 output it costs $0.70, a 32.7% cut.

| # | Check | Req |
|---|---|---|
| A1 | `criteria.BARS["cost_cut_min"] == 0.40`, and the text of `criteria.py` contains "week of engineering" and "49%". `set(criteria.QUALITY_BARS) == set(BARS) - {"cost_cut_min"}`, and `criteria.MUST_MEASURE` is the three quality, slice and safety keys. `config.PRICES` has exactly the two gpt-oss models with 0.17/0.36 and 0.33/0.71, `PRICES_AS_OF == "2026-12-12"` and `PRICES_URL == "https://groq.com/pricing"`. | 1, 2, 3 |
| A2 | `FakeGroq(..., usage={"prompt_tokens": 100, "completion_tokens": 50, "reasoning_tokens": 30})` gives `ChatResult(completion_tokens=50, reasoning_tokens=30)`, so reasoning is not added. `run_eval` writes `tokens == {"prompt": 100, "completion": 50, "reasoning": 30}`. With the default fake, `reasoning_tokens is None` and `tokens` has no `reasoning` key. | 4, 5 |
| A3 | A cache round-trip keeps `reasoning_tokens`. A cache file written without the field, as before this slice, loads with `reasoning_tokens is None`. `llm_client.cache_key(...)` for a fixed request equals the hex string computed on the pre-slice code, hard-coded in the test. | 4 |
| A4 | `summarize(folder)` with no prices uses `config.PRICES`. The reference costs $1.04, the candidate $0.53, and the "Cost cut vs reference" row has value about 0.490 and `met` True. A row with completion 1,000 and reasoning 400 costs the same as one without reasoning. `summary["prices"]["source"] == "config"`. | 3, 6, 7 |
| A5 | Over runs: a candidate with run 0 at 1,000 output tokens and run 1 at 2,000 has `per_run` equal to [cost at 1,000, cost at 2,000] and `per_1k` equal to their mean. A `model_error` row with `tokens: None` is left out and counted in `rows_without_tokens`. A row with `cached: true` is counted. | 6 |
| A6 | Per system: an experiment with the reference, the candidate (effort `low`, 1,000/1,000) and `gptoss20b-high-x` (effort `high`, 1,000/3,000) gives the candidate `meets_cost_bar` True and the high system False. The markdown cost table shows "yes" and "NO" on those rows, "low" and "high" in the Effort column, and `-` for a `floor-idk` system. | 8, 12 |
| A7 | Cost per correct answer: the candidate at a 0.5 pass rate and $0.53 has `per_1k_correct` about 1.06. At a 0 pass rate it is `None`, shown as `-` in the cost table. No criterion row mentions "correct answer". | 9 |
| A8 | Switch: every quality row met (or `None` for latency, stability and judge) and a 49.0% cut gives `decision == "switch"`. The markdown has "Recommendation:", the candidate's model id and "49.0%". `to_confirm` contains "Judge validity (kappa)" and "Judge bias (self-preference)", and the text says "Still to confirm". | 10 |
| A9 | Keep on cost: the candidate at 2,000/1,000 gives "keep", reason `cost`, a "32.7%" saving, a "21.1%" shortening, and output tokens "1000" now and "789" needed. `needed_output_cut` returns about 0.211. With the candidate at 4,000/1,000 it returns `None`, and the text says shorter answers alone cannot reach the bar. | 10, 11 |
| A10 | Keep on quality: an answer-quality drop of more than 3 points with a 49% cut gives "keep", reason `quality`. The text names "Answer quality" and contains "whatever the saving". A safety failure alone gives the same result. | 10 |
| A11 | Undecided and provisional: an experiment without the candidate, or with no safety-slice rows (safety `None`), gives "undecided" and names what is missing. The same "switch" data with `split: "dev"` in the manifest starts its text with "Provisional (split: dev". A manifest with no split recorded gets no prefix. | 10 |
| A12 | Override and limitations: `main([folder, "--prices", f])` with a file pricing 20B at 0.30/0.60 gives the same recommendation, the same "Cost cut vs reference" value and `met`, and the same markdown apart from an added "## Sensitivity (prices from f)" section that shows the override's numbers ($0.90, a 13.5% cut) and says they do not change the decision. `summary.json` `prices.source` stays `"config"` and `sensitivity.source` is the path. A model with no price (`qwen/qwen3.8-27b`) shows `-`. The default output contains "2026-12-12", "https://groq.com/pricing" and "Prices change". A row with reasoning 60 and completion 50 makes the output contain "Warning: 1 rows". | 7, 13 |
| A13 | The full suite passes with `python3 -m unittest discover -s tests -t .`: 189 existing tests plus the new ones, all OK. No existing test is changed. `TestSummarize.test_summary_tables_and_criteria` still finds "misses at least one bar", and `test_harness.py:252` still sees `{"prompt": 10, "completion": 5}`. | all |
| A14 | Lint: ruff is not installed locally, so the stand-in check reuses `unused_imports` from `tests.test_rate_limits` and finds nothing in `config.py`, `criteria.py`, `llm_client.py`, `eval_runner.py`, `summarize.py`, `tests/fakes.py` and `tests/test_cost.py`. ruff `E,F,W` runs in CI. | all |
| A15 | README contains "40% or more", "week of engineering", "Prices change", "--prices" and "merge commit". It no longer tells the user to create `prices.json`. | 14, 15 |
| A16 | Word report: `build_report.build(...)` with placeholder images (as in `tests/test_report.py`) gives a `document.xml` that contains "At least 40% cheaper", "Settled before the main run" and "Prices change". It does not contain "At least 50% cheaper", "Settle the cost bar" or "49% against a 50% bar". The committed `LLM_Evaluation_Report.docx` passes the same string checks, which proves it was rebuilt. Each checked string must sit in one plain run, with no bold inside it. | 16 |
| A17 | `docs/wiki/Slice-12-Cost-Bar.md` has the three headings and names every `test_a*` method in `tests/test_cost.py` in backticks, as in slice 11's A14 test. `Home.md` contains `\|Slice-12-Cost-Bar]]`. | 17 |
| A18 | Process (manual): on merge, `git log -1 --format=%cI <merge sha>` comes earlier than the `run_at` of every result file under any `runs/` experiment. At merge time, no `runs/pilot` or `runs/main` exists. The verifier records the timestamp on the PR. | 14 |

Suggested test names: `test_a1_bar_reason_and_prices`, `test_a2_reasoning_tokens_recorded_not_added`, `test_a3_cache_compatible`, `test_a4_default_prices_cost_and_cut`, `test_a5_averaged_over_runs`, `test_a6_cost_bar_per_system`, `test_a7_cost_per_correct_answer`, `test_a8_recommend_switch`, `test_a9_recommend_keep_on_cost_with_shortening`, `test_a10_recommend_keep_on_quality`, `test_a11_undecided_and_provisional`, `test_a12_override_and_limitations`, `test_a14_no_unused_imports`, `test_a15_readme`, `test_a16_word_report_text`, `test_a17_wiki_and_home`.

## Technical approach
- **`criteria.py`**: change the bar and its comment, rewrite the docstring's decision rule, and add `QUALITY_BARS` and `MUST_MEASURE`.
- **`config.py`**: add `PRICES_AS_OF`, `PRICES_URL` and `PRICES` near the model settings, with a comment.
- **`llm_client.py`**: add the new field. In `chat`, set `reasoning_tokens=getattr(getattr(usage, "completion_tokens_details", None), "reasoning_tokens", None)`. `AnswerCache.get` already does `ChatResult(**data)`, so old files work with no change.
- **`eval_runner.py`**: build the `tokens` dict, then add `reasoning` if it is not `None`.
- **`summarize.py`**:
  - `system_stats` adds `mean_tokens["reasoning"]`, the reasoning-row count, `per_run_tokens` (mean prompt and completion per run), `rows_without_tokens`, and `effort`.
  - `cost_per_1k(stats, prices)` keeps its signature and formula. A new `cost_block(sid, stats, ref_stats, prices)` builds the per-system `cost` dict. `needed_output_cut(...)` and `recommend(...)` are new.
  - `check_criteria` adds `bar_key` to every row and drops the "add prices.json" note, which now reads "no price for <model>".
  - `render` adds the cost section, the limitations line, the warning and the recommendation.
  - `summarize(folder, prices=None)` resolves the price source.
  - `main` keeps `--prices`.
- **`tests/fakes.py`**: `FakeGroq(replies, usage=None)`. `usage` is a dict or a `kwargs -> dict` callable with `prompt_tokens`, `completion_tokens` and an optional `reasoning_tokens`. When `reasoning_tokens` is present, it is placed under `completion_tokens_details`. The default stays 10/5/15 with no details.
- **`report/layout.py`**: text edits only (Req 16). Keep each string that A16 checks out of `**bold**` markup, so it stays in one Word run.
- Keep the code simple and the writing plain. Lines may run to 110 characters (`ruff.toml`).

## Slices
1. **12 Cost bar and cost method** ✅ (one PR, branch `slice/12-cost-bar`). Files: `criteria.py`, `config.py`, `llm_client.py`, `eval_runner.py`, `summarize.py`, `tests/fakes.py`, `tests/test_cost.py`, `README.md`, `report/layout.py`, `LLM_Evaluation_Report.docx`, `docs/wiki/Slice-12-Cost-Bar.md`, `docs/wiki/Home.md`. Suggested order inside the session: bar and prices (A1), then tokens (A2, A3), cost (A4 to A7), recommendation (A8 to A12), docs and report (A15 to A17), and finally the full suite and lint (A13, A14). Check: A1 to A17 pass, and A18 is recorded at merge.

## Deployment notes
- No new environment variables, secrets, Docker changes or workflow changes. `tests.yml` picks up `tests/test_cost.py` on its own.
- **Order matters.** Merge this PR, which already includes PRs #15, #16 and #17, before running the pilot or the main run. Do not run `run_experiments.py` on this branch. The merge timestamp is the evidence for Req 14.
- Before the main run, re-check https://groq.com/pricing by hand. If the prices differ, do not edit `config.PRICES` after any run exists. Report the change as a limitation, and use `--prices` for a sensitivity line.
- Rebuilding the report needs a Chromium-based browser. Under WSL, `report/build_report.py` finds Windows Edge. Commit the rebuilt `.docx`.
- The existing `.cache/answers/` stays valid, because no cache keys change. Rows from those entries show no reasoning tokens.

## Open questions (with defaults)
1. **Is `completion_tokens` inclusive of reasoning on Groq's chat completions endpoint?** Default: yes, based on the SDK's field layout and the reasoning docs. Req 13's warning flags the opposite case. Before the main run, a single `reasoning_effort: "high"` request to gpt-oss-20b can confirm it: check that `completion_tokens >= reasoning_tokens` and that the visible answer is shorter than `completion_tokens`. It is optional and not part of this slice's checks.
2. **Add a gpt-oss-20b high-effort system?** Default: no. It would add about 1,200 calls to the main run (3 runs x 200 test items, each with one answer call and one judge call), and the candidate is fixed at low effort. The per-system cost bar is ready for it if added later.
3. **Price the qwen27b system?** Default: no. There is no committed price, and it is not a switch candidate. It shows `-`.
4. **Apply the 50% prompt-cache discount?** Default: no. It depends on traffic. `prompt_tokens_details.cached_tokens` could be recorded later the same way as reasoning tokens.
5. **Keep `--prices`?** Default: yes, as a sensitivity tool only. The decision always uses the committed prices, and the output labels which prices were used.
6. **Does "Still to confirm" make a switch recommendation too weak?** Default: no. The judge bars come from the agreement study, which `summarize.py` does not read. Reading `bias.json` and the agreement results into `summarize.py` is a possible later slice.
