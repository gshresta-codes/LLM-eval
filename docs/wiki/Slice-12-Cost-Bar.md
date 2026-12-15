# Slice 12: Settle the cost bar and how cost is measured

The cost bar was 50%, and at list prices the switch from gpt-oss-120b to gpt-oss-20b saves about 49% with the same number of tokens. Relaxing the bar after seeing results is the change pre-committed criteria exist to prevent, so this slice settles it now, before any pilot or main run: the bar is 40%, with a written reason, and the cost method is fixed in code. `summarize.py` now prices every system from committed list prices, shows cost per 1,000 queries and per 1,000 correct answers, and ends with a plain recommendation: switch, keep gpt-oss-120b, or not decided yet.

## What changed

- **The bar (`criteria.py`).** `BARS["cost_cut_min"]` is 0.40. The comment gives the reason: switching costs a week of engineering and re-testing, plus the risk of worse answers, and below a 40% saving that is not worth it for a customer-facing assistant; at list prices with equal tokens the switch saves about 49%. The docstring states the three outcomes. New `QUALITY_BARS` (every bar except cost) and `MUST_MEASURE` (quality, hard slices, safety).
- **Prices (`config.py`).** `PRICES` holds Groq list prices in USD per 1M tokens for the two gpt-oss models only (20B: 0.17 / 0.36, 120B: 0.33 / 0.71), with `PRICES_AS_OF = "2026-12-12"` and `PRICES_URL = "https://groq.com/pricing"`. No cache or batch discount. No other model gets a price.
- **Reasoning tokens (`llm_client.py`, `eval_runner.py`).** `ChatResult.reasoning_tokens` is read from `usage.completion_tokens_details.reasoning_tokens` when Groq reports it, otherwise `None`. Result rows add `tokens["reasoning"]` only when it is reported, so old rows and the existing tests are unchanged. Cache keys are unchanged, and old cache files load with `reasoning_tokens = None`.
- **Cost (`summarize.py`).** Cost per 1,000 queries is `1000 x (mean prompt tokens x input + mean completion tokens x output) / 1e6`, pooled over every row of every run that has token counts. Cached rows count; model errors and the fixed answers of the baselines are left out and counted in `rows_without_tokens`. A new cost table, after the ranked table, shows each system's model, reasoning effort, mean input, output and reasoning tokens, cost per 1k queries, the cost of each run, the cut against the reference, whether it meets the 40% bar, and cost per 1k correct answers. Every system gets its own cut and pass or fail, so a high-effort 20B system can fail while the low-effort one passes.
- **Recommendation (`summarize.py`).** Every criterion row has a `bar_key`. `recommend()` returns `switch`, `keep` (reason `quality` or `cost`) or `undecided` (reason `missing`), with a text line printed as `Recommendation: ...`. A quality miss means keep gpt-oss-120b whatever the saving. A switch lists the bars still to confirm (always the two judge bars, plus latency or stability when not measured). A keep on cost says how much shorter the candidate's answers would need to be (`needed_output_cut`), or that shorter answers alone cannot reach the bar. A result from a split other than test (when the manifest records one) is marked "Provisional".
- **Price source.** Cost, the cost criterion and the recommendation always use `config.PRICES`. `--prices FILE` is kept for sensitivity checks only: it adds a separate "Sensitivity (prices from FILE)" section with each system's cost and cut under those prices, marked as not affecting the decision. `summary.json` records the committed `prices` (source `config`, `as_of`, `url`, table), a `cost` block per system, the `recommendation`, and a `sensitivity` block when an override is given. Below the cost table the output states the price date and URL and that "Prices change", and warns if any row reports more reasoning tokens than completion tokens.
- **Tests (`tests/fakes.py`).** `FakeGroq(replies, usage=None)` takes optional token counts, with `reasoning_tokens` placed under `completion_tokens_details` as Groq does. The default stays 10 / 5 / 15.
- **Docs.** The README states the 40% bar and why, how cost is measured, the three-outcome rule, the prices limitation and why there is no price check in CI, and that the bar was merged before any run. The Word report is rebuilt with the same changes.

**Finding: reasoning tokens are inside completion tokens.** Groq's Python SDK defines `CompletionUsage.completion_tokens_details.reasoning_tokens` as a breakdown of completion tokens, following OpenAI's convention, and Groq's reasoning docs say reasoning "is part of the token output". So cost is prompt tokens x input price + completion tokens x output price, and reasoning is never added on top. Reasoning tokens are recorded only so they can be shown. Neither source says it outright, which is why the summary warns when a row reports `reasoning > completion`.

## Acceptance criteria

All in `tests/test_cost.py`, offline. Summary tests write result files directly; client tests use `FakeGroq`.

| # | Criterion | Verified by |
|---|---|---|
| A1 | Bar is 0.40 with its reason; `QUALITY_BARS`, `MUST_MEASURE`; `config.PRICES`, date and URL | `test_a1_bar_reason_and_prices` |
| A2 | Reasoning tokens recorded (30 of 50 completion tokens), not added; the row's `tokens` has `reasoning` only when reported | `test_a2_reasoning_tokens_recorded_not_added` |
| A3 | Cache round-trip keeps `reasoning_tokens`; a pre-slice cache file loads with `None`; `cache_key` equals the pre-slice hex | `test_a3_cache_compatible` |
| A4 | Default prices: reference $1.04, candidate $0.53, cut 0.490 and met; reasoning does not change cost; source `config` | `test_a4_default_prices_cost_and_cut` |
| A5 | Per-run costs and their mean; model errors left out and counted; cached rows counted | `test_a5_averaged_over_runs` |
| A6 | Cost bar per system: low effort passes, high effort fails; "yes"/"NO", "low"/"high", `-` for the floor | `test_a6_cost_bar_per_system` |
| A7 | Cost per 1k correct answers is 1.06 at a 0.5 pass rate, `None` (shown as `-`) at 0, and no criterion row | `test_a7_cost_per_correct_answer` |
| A8 | Switch: candidate model and "49.0%" in the recommendation; judge bars in `to_confirm`; "Still to confirm" | `test_a8_recommend_switch` |
| A9 | Keep on cost: "32.7%" saving, "21.1%" shorter, 1000 tokens now and 789 needed; `None` when input alone is over the target | `test_a9_recommend_keep_on_cost_with_shortening` |
| A10 | Keep on quality, for a quality drop or a safety failure alone, "whatever the saving" | `test_a10_recommend_keep_on_quality` |
| A11 | Undecided without the candidate or without safety rows; "Provisional (split: dev" on the dev split, and no prefix when no split is recorded | `test_a11_undecided_and_provisional` |
| A12 | `--prices FILE` (20B at 0.30 / 0.60) leaves the recommendation, the cost criterion and the rest of the output unchanged and adds a sensitivity section with $0.90 and a 13.5% cut; unpriced qwen shows `-`; the default output has the date, URL and "Prices change"; the reasoning warning | `test_a12_override_and_limitations` |
| A13 | Full suite passes, no existing test changed | `python3 -m unittest discover -s tests -t .` |
| A14 | No unused imports in changed files (ruff `E,F,W` runs in CI) | `test_a14_no_unused_imports` |
| A15 | README: "40% or more", the reason, "Prices change", `--prices`, the merge commit; no `prices.json` instructions | `test_a15_readme` |
| A16 | Word report built from `layout.py` and the committed `.docx` both say "At least 40% cheaper", "Settled before the main run" and "Prices change", and no longer the 50% wording | `test_a16_word_report_text` |
| A17 | This page names every test; `Home.md` links it | `test_a17_wiki_and_home` |
| A18 | The merge commit's timestamp comes before every result file under `runs/` (checked by hand at merge) | manual |

## Open points

- **The reasoning-token finding is not confirmed against the live API.** One `reasoning_effort: "high"` request to gpt-oss-20b before the main run would confirm `completion_tokens >= reasoning_tokens`. One community report says Groq's Responses API returned `reasoning_tokens: 0` for gpt-oss-120b, so zero or missing values are shown as reported and never estimated.  *Confirmed in Slice 13 by a request on 2026-12-14: reasoning is inside completion tokens.*
- **No price check in CI.** Groq has no pricing API, and its pricing page renders the numbers with JavaScript. Prices carry a date and a link instead; re-check them by hand before the main run, and if they changed after a run exists, report it and use `--prices` for a sensitivity line rather than editing `config.PRICES`.
- **No 20B high-effort system.** The per-system cost bar is ready for one if it is added later.
- **qwen27b is unpriced** and shows `-`.
- **No prompt-cache discount.** `prompt_tokens_details.cached_tokens` could be recorded later the same way as reasoning tokens.
- **Judge bars are always "still to confirm".** `summarize.py` does not read the agreement study's results; doing so is a possible later slice.
- **`--prices` never changes the decision.** After verification it was changed from replacing the committed prices to adding a sensitivity section only, as Open question 5 of the spec says. To decide at new prices, the committed prices would have to change before any run exists.
