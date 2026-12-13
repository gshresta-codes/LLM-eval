# Slice 11: Stop cleanly on rate limits and resume

When Groq's daily rate limit ran out partway through a run, the client retried five times, gave up, and the runner recorded every remaining item as a "model error". The result file looked finished, so a re-run skipped it, and the error rows ended up in the summary. This slice makes a used-up rate limit stop the run cleanly, and makes re-running the same command after the limit resets finish only the missing work, using cached answers.

## What changed

- **Client (`llm_client.py`).** New `RateLimitExhausted(RuntimeError)` with `model` and `retry_after`. Its message names the model and the wait Groq asked for ("retry after 3600s", or "wait unknown"), and it is raised `from` the original error. A 429 (status on the error or its `response`, or an error type named `RateLimitError`) whose `retry-after` is over `MAX_WAIT_S = 120` raises at once, without sleeping. A 429 with a shorter wait is still slept and retried, and five 429s in a row raise `RateLimitExhausted`. 5xx, connection and timeout errors are unchanged: the original error is re-raised after the retries.
- **Runner (`eval_runner.py`).** `run_eval` re-raises `RateLimitExhausted` from both the answer call and the judge call, like `ModelUnavailable`, so no result file is written. Answers and verdicts from before the stop stay in the cache. Every row now has `error_kind`: `null`, `"model_error"` or `"scorer_error"`. `eval_runner.py` exits 3 on a rate limit.
- **Experiments (`run_experiments.py`).** On a rate limit the experiment stops, writes `manifest.json` with `"complete": false`, `"stopped_at": {"system", "run_index", "error"}` and only the finished files, and exits with `EXIT_RATE_LIMITED = 3` after printing "Re-run the same command after the limit resets". A finished run writes `"complete": true, "stopped_at": null`. On resume, an existing file is skipped only if `is_complete` says so: a row with `error_kind` `"model_error"`/`"scorer_error"`, or an older row with no `error_kind` and no answer, makes the file be redone. `--keep-errors` keeps such files; `--force` still redoes everything. Cache keys are unchanged, so a re-run hits the cache for every completed call, and the `runs/` folders corrupted before this slice are repaired by re-running the original command.
- **CI gate (`ci_gate.py`).** A rate limit prints `::error::...` and a summary block saying "**FAILED**: Groq rate limit reached" and "re-run the job after the limit resets; this is not a regression". It exits 1 as before, and writes neither `gate.json` nor the baseline.
- **Agreement study (`agreement.py judge` and `bias`).** A rate limit prints how to resume (cached verdicts make the re-run cheap) and exits 3. `judge_verdicts.json` and `bias.json` are written only when everything has finished, so nothing partial is saved.
- **Model check (`check_models.py --probe`).** A used-up quota no longer marks a model "not served": it stays available, with "not probed: rate limit reached" in the table.
- **Wiki sync.** The generated Home page now describes the gpt-oss-120b question.

## Acceptance criteria

All in `tests/test_rate_limits.py`, offline with `FakeGroq`.

| # | Criterion | Verified by |
|---|---|---|
| A1 | A 429 with `retry-after: 3600` raises `RateLimitExhausted` after 1 call, no sleeps; message names the model and 3600 | `test_a1_long_retry_after_raises_at_once` |
| A2 | Five 429s without a header raise after 5 calls, sleeping 2, 4, 8, 16 s; `RateLimitError` type name and `response.status_code` also count | `test_a2_five_429s_without_header_raise_after_backoff`, `test_a2_rate_limit_error_type_name_counts`, `test_a2_status_on_response_counts` |
| A3 | A 429 with `retry-after: 3` (or exactly 120) is slept and retried | `test_a3_short_retry_after_is_retried`, `test_a3_retry_after_at_max_wait_is_retried` |
| A4 | Five 503s re-raise the original error, not `RateLimitExhausted` | `test_a4_server_errors_reraise_original` |
| A5 | A rate limit on an answer call or a judge call stops `run_eval` with no result file; earlier answers are cached | `test_a5_answer_rate_limit_stops_run_without_result_file`, `test_a5_judge_rate_limit_stops_run_without_result_file` |
| A6 | Rows carry `error_kind`: `None`, `"model_error"`, `"scorer_error"` | `test_a6_error_kind_on_rows`, `test_a6_scorer_exception_gives_scorer_error` |
| A7 | A rate limit in system 2 returns 3, prints "Re-run the same command", and writes a manifest with `complete: false`, `stopped_at.system` and only system 1's file | `test_a7_stop_writes_incomplete_manifest_and_returns_3` |
| A8 | The same command again returns 0 with `complete: true`, skips system 1, calls the API only for system 2's uncached items, and marks earlier items `cached: true` | `test_a8_rerun_resumes_from_cache_and_completes`, `test_a8_complete_run_writes_complete_manifest` |
| A9 | An old-style file with a missing answer is redone, kept with `--keep-errors`; a clean file is skipped either way; `--force` still redoes | `test_a9_old_style_file_with_missing_answer_is_redone`, `test_a9_keep_errors_skips_old_style_file`, `test_a9_clean_file_is_skipped_with_and_without_keep_errors`, `test_a9_force_redoes_clean_file`, `test_a9_is_complete` |
| A10 | The CI gate returns 1 with `::error::` and "rate limit", the summary says "not a regression", and no `gate.json` or baseline is written | `test_a10_ci_gate_rate_limit_fails_without_gate_json` |
| A11 | `agreement.py judge` returns 3 and leaves `judge_verdicts.json` byte-for-byte unchanged | `test_a11_agreement_judge_rate_limit_leaves_verdicts_unchanged` |
| A12 | The full suite passes; the only changed existing test is `test_gives_up_after_max_attempts`, which now expects `RateLimitExhausted` | `python3 -m unittest discover -s tests -t .` |
| A13 | No unused imports in changed files (ruff is not installed locally, so an AST check stands in; ruff `E,F,W` runs in CI) | `test_a13_no_unused_imports_in_changed_files` |
| A14 | README "How to run" covers exit code 3, resume and `--keep-errors`; this page names the tests and `Home.md` links it | `test_a14_readme_wiki_and_home` |

`eval_runner.py` exiting 3 (Req 12) is covered by `test_req12_eval_runner_main_returns_3`. Added after verification: `agreement.py bias` returns 3 and writes nothing (`test_agreement_bias_rate_limit_returns_3_and_writes_nothing`), and a rate-limited model probe is not reported as unavailable (`test_model_probe_rate_limit_is_not_unavailable`).

Suite on this branch: 161 existing tests plus 26 new ones, 187 tests, OK. Independent verification: PASS on A1–A14, including the original bug reproduced on `main` and repaired by re-running on this branch with `main`'s cache.

## Open points

- **No waiting for the limit to reset.** A run stops and must be re-run by hand (or by a scheduled job that treats exit code 3 as "retry tomorrow"). Sleeping until the reset, throttling or budgeting requests are out of scope.
- **The wait is read only from the `retry-after` header.** Groq's error text ("Please try again in 7m12s") is not parsed; without the header the message says "wait unknown".
- **`MAX_WAIT_S` is a module constant (120 s)**, not a CLI flag.
- **Files with `scorer_error` rows are redone on resume**, even if the error (for example a judge parse crash) will happen again. It is cheap; `--keep-errors` opts out.
- **`summarize.py` does not warn when `manifest.complete` is false.** Summarising a stopped experiment shows only the files finished so far.
- **`agreement.py judge` saves nothing until every setup finishes.** The cache makes the re-run cheap; saving per setup was not needed.
- **`complete: true` can include kept errors.** With `--keep-errors`, or when an item fails every time (for example a 400), the manifest still says `complete: true`. Check `error_kind` in the result files, or add a `has_errors` flag later.
