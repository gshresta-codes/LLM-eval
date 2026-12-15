# Slice 11: Stop cleanly on rate limits and resume

## Goal
When Groq's rate limit runs out partway through a run, stop the run cleanly instead of writing a result file full of fake "model errors". Re-running the same command after the limit resets then finishes only the missing work, using cached answers. This is for the person running the study and for the scheduled CI jobs.

## Scope
In scope: `llm_client.py`, `eval_runner.py`, `run_experiments.py`, `ci_gate.py`, `agreement.py` (`judge` only), README "How to run", wiki page, `tests/test_rate_limits.py`.
Out of scope: waiting or sleeping until the limit resets, request throttling or budgeting, changes to `summarize.py`/`errors.py` (once this ships they no longer see rate-limit rows), the `bias` subcommand, and any change to how 5xx or connection errors are handled.

## Requirements
1. `llm_client.RateLimitExhausted(RuntimeError)` has the attributes `model` and `retry_after` (float or None). Its message names the model and the wait Groq asked for ("retry after 3600s", or "wait unknown"), and it is raised `from` the original error.
2. `chat` raises `RateLimitExhausted` (a) after `MAX_ATTEMPTS` 429s in a row, and (b) at once, without sleeping, when a 429's `retry-after` is greater than `MAX_WAIT_S = 120`. A 429 counts if `status_code == 429` (on the error or on its `response`) or the error's type name is `RateLimitError`. A 429 with a wait of 120 s or less is still retried as it is now.
3. When 5xx, connection or timeout errors use up all the retries, the original error is re-raised as it is now.
4. `run_eval` re-raises `RateLimitExhausted` from both the answer call and the judge (scorer) call, like `ModelUnavailable`. No result file is written. Answers and verdicts obtained before the stop stay in the `AnswerCache`.
5. Each result row gets an `error_kind` field: `null` on success, `"model_error"` when the answer call failed, and `"scorer_error"` when scoring failed.
6. The cache keys stay the same across re-runs. An answer key depends on model, messages, temperature, max_tokens, params and the salt `run{run_index}`. A judge key depends on the judge prompt (which includes the answer) and has no salt. So a re-run with the same arguments hits the cache for every completed call. Nothing in this slice may change either key.
7. `run_experiment` stops the whole experiment on `RateLimitExhausted`. It writes `manifest.json` with `"complete": false`, `"stopped_at": {"system", "run_index", "error"}` and `files` set to the files finished so far, then re-raises. A run that finishes writes `"complete": true` and `"stopped_at": null`.
8. `run_experiments.main` catches `RateLimitExhausted` and prints `Rate limit reached: <msg>. Re-run the same command after the limit resets; finished files are kept, answers are cached.` It returns `EXIT_RATE_LIMITED = 3`. A `ModelUnavailable` still returns 1.
9. On resume, an existing result file is skipped only if it is complete. A file is incomplete if any row has `error_kind` set to `"model_error"` or `"scorer_error"`, or (for files written before this slice) a row has no `error_kind` key and `actual is None`. Incomplete files are redone. `--keep-errors` keeps them as they are, and `--force` still redoes every file.
10. `ci_gate.main` catches `RateLimitExhausted`. It prints `::error::<msg>`, prints a markdown block to stdout and appends it to `--summary`, and returns 1. The block says "**FAILED**: Groq rate limit reached" and "re-run the job after the limit resets; this is not a regression". It writes no `gate.json` and does not touch the baseline.
11. `agreement.py judge` catches `RateLimitExhausted`. It prints a message saying to re-run and that cached verdicts make the re-run cheap, and returns 3. `judge_verdicts.json` is left unchanged: no partial setup is written.
12. `eval_runner.main` catches `RateLimitExhausted`, prints the message and returns 3.
13. Docs: README "How to run" explains exit code 3, resume and `--keep-errors`. `docs/wiki/Slice-11-Rate-Limits.md` follows the format of `Slice-10-Models.md` (What changed, Acceptance criteria table naming the tests, Open points). `Home.md` lists Slice 11.

## Acceptance criteria
All tests run offline with `tests.fakes.FakeGroq` in the new file `tests/test_rate_limits.py`. The 429 test errors carry `status_code = 429` and, where needed, `response=SimpleNamespace(headers={"retry-after": "..."})`.

| # | Check | Req |
|---|---|---|
| A1 | A 429 with `retry-after: 3600` raises `RateLimitExhausted` after 1 call with no sleeps. The message contains the model id and `3600`. | 1, 2 |
| A2 | 5 x 429 with no header raises `RateLimitExhausted` after 5 calls, with sleeps `[2, 4, 8, 16]`. | 2 |
| A3 | A 429 with `retry-after: 3` followed by "ok" succeeds, with sleeps `[3.0]`. | 2 |
| A4 | 5 x 503 still raises the original 503 error, not `RateLimitExhausted`. | 3 |
| A5 | `run_eval` (exact_match) where item 3 of 5 gets a 429 with `retry-after: 3600` raises, and no `r.json` exists. The same happens when only the judge call is rate-limited (llm_judge). | 4 |
| A6 | `run_eval` with a `ValueError` on one item writes a row with `error_kind == "model_error"`. Successful rows have `error_kind is None`. A scorer exception gives `"scorer_error"`. | 5 |
| A7 | In `run_experiments.main` with 2 systems and exact_match, the fake rate-limits partway through system 2. It returns 3 and prints "Re-run the same command". The manifest has `complete: false` and `stopped_at.system == <system 2>`, and lists only system 1's file. | 7, 8 |
| A8 | The same command run again (fake now succeeds, same temp cache) returns 0 and `manifest.complete` is true. System 1 is skipped. New API calls are made only for system 2's items that were not cached, and the rows for items answered before the stop have `cached: true`. | 6, 7, 9 |
| A9 | An old-style result file (rows without `error_kind`, one row `actual: null`) is redone. With `--keep-errors` it is skipped. A clean file is skipped in both cases. | 9 |
| A10 | `ci_gate.main` with a 429 (`retry-after: 3600`) returns 1. Stdout contains `::error::` and "rate limit", the summary file contains "not a regression", and there is no `gate.json`. | 10 |
| A11 | `agreement.main(["--dir", d, "judge"])` with a 429 returns 3, and an existing `judge_verdicts.json` is byte-for-byte unchanged. | 11 |
| A12 | The full suite passes: `python -m unittest discover -s tests` gives 161 existing tests plus the new ones, all OK. `test_gives_up_after_max_attempts` in `tests/test_harness.py` is updated to expect `RateLimitExhausted`, which is the only intended change to an existing test. | all |
| A13 | Lint is clean (ruff `E,F,W` in CI). ruff is not installed locally, so the check here is an AST script that finds no unused imports in any changed file. | all |
| A14 | README and the wiki page exist, the wiki page's table names the tests above, and `Home.md` links `Slice-11-Rate-Limits`. | 13 |

## Technical approach
- `llm_client.py` adds `MAX_WAIT_S = 120`, `_is_rate_limit(exc)` and `RateLimitExhausted`. In the retry loop, a rate-limit error raises at once if `_retry_after(exc) > MAX_WAIT_S`, otherwise sleeps and retries, and raises `RateLimitExhausted` on the last attempt. Errors that are not rate limits keep the current code path.
- `eval_runner.py` changes `except ModelUnavailable` to `except (ModelUnavailable, RateLimitExhausted)` in both places and adds `error_kind` to every row.
- `run_experiments.py` adds `is_complete(result) -> bool` (Req 9), `EXIT_RATE_LIMITED = 3`, a `--keep-errors` flag and a `try/except` around the system loop that writes the manifest. The manifest is built by a small helper used in both the normal and the stopped case.
- `ci_gate.py` adds a second `except` branch that reuses the existing summary-writing pattern.
- `agreement.py` wraps the `judge_sample` call in `cmd_judge`, so the write happens only on success.
- Tests isolate the cache with `mock.patch("eval_runner.AnswerCache", lambda: llm_client.AnswerCache(tmp))`. They never write to `.cache/` in the repo.

## Slices
1. **11a Client**: `llm_client.py`, `tests/test_rate_limits.py` (A1-A4), `tests/test_harness.py`. Check: A1-A4 and the full suite. ✅
2. **11b Runner**: `eval_runner.py`, tests A5 and A6. Check: A5, A6 and the full suite. ✅
3. **11c Experiments resume**: `run_experiments.py`, tests A7-A9. Check: A7-A9. ✅
4. **11d Gate and agreement**: `ci_gate.py`, `agreement.py`, tests A10 and A11. Check: A10, A11. ✅
5. **11e Docs**: `README.md`, `docs/wiki/Slice-11-Rate-Limits.md`, `docs/wiki/Home.md`. Check: A12-A14. ✅

These can also ship as one PR, but each step should pass on its own.

## Deployment notes
No new environment variables, secrets or Docker changes. CI workflows are unchanged: the gate still exits 1. A scheduled workflow that calls `run_experiments.py` can treat exit code 3 as "retry tomorrow". The existing `runs/` folders with corrupted files are fixed by re-running the original command (Req 9), with no manual cleanup.

## Open questions (with defaults)
1. Should the wait time also be read from Groq's error text ("Please try again in 7m12s") when there is no header? Default: no. Use only the header and say "wait unknown" otherwise.
2. Is `MAX_WAIT_S` 120 s or configurable? Default: a module constant of 120, not a CLI flag.
3. Should resume also redo files with `scorer_error` rows (for example a judge parse crash that will fail again)? Default: yes. It is cheap, and `--keep-errors` is there for the user to opt out.
4. Should `summarize.py` warn when `manifest.complete` is false? Default: out of scope here. Record it as an open point in the wiki page.
5. Should `agreement.py judge` save each setup as it finishes? Default: no. The cache already makes the re-run cheap, and a single write at the end avoids partial output.
