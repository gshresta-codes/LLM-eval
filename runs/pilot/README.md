# Pilot on the 40 tuning questions (16 December 2026, UTC)

This folder holds the dev-set pilot exactly as the run wrote it. No result file has been
edited. The result is provisional: 40 tuning questions, 1 run, not the test set.

## What ran

```bash
python run_experiments.py --name pilot --split dev --runs 1
```

Two systems: the reference `gptoss120b-default` (gpt-oss-120b, original prompt) and the
candidate `gptoss20b-cautious-fewshot` (gpt-oss-20b, cautious prompt and two worked
examples). 40 questions each, so 80 answer calls and 80 judge calls (Qwen 3.8 27B):
160 calls in all. The run started at 00:46 UTC on 16 December 2026 and finished at 00:54 UTC.
The reference's result file was written at 00:50:10 UTC; `manifest.json` (`created_at`
00:54:04) was written when the run finished.

## Where it ran

- Actions run: https://github.com/gshresta-codes/LLM-eval/actions/runs/49686540098
  (created 2026-12-16 00:46:21 UTC, finished with success at about 00:54 UTC).
- Tag: `pilot-2026-12-16`, an annotated tag on GitHub.
- Commit: `ace02e69d45b7692cff4a023b0fe51375d5c717b`. That is slice 13's tip `b8dd0b1`
  plus a temporary workflow file, and nothing else. The tag keeps the commit reachable
  after the temporary branch is deleted.

## Why `dirty` is `true`

`gptoss120b-default__run0.json` has `"dirty": false`, while
`gptoss20b-cautious-fewshot__run0.json` and `manifest.json` have `"dirty": true`.
`eval_runner.git_commit()` marks a run dirty when `git status --porcelain` prints anything.
`runs/pilot/` is not in `.gitignore`, so once the first result file was written into the
working tree, every later check saw an untracked file. The checkout was clean when the run
started, as the first file shows, and the code that ran is exactly commit `ace02e69`.

## The account limits

The study tests the models as Groq serves them on its free tier, the setting a small team
would start from, and the design is sized to fit it: 200 test questions, cached answers,
and a runner that stops cleanly at the daily limit and resumes the next day.

The limits were read from Groq's response headers with one-token requests sent from
GitHub Actions:

| When (UTC) | Model | What the headers said |
| --- | --- | --- |
| 2026-12-15, about 01:08 | openai/gpt-oss-120b | HTTP 429, `x-ratelimit-limit-requests` 100, remaining 0, message "requests per day (RPD): Limit 100", `retry-after` 864 s |
| 2026-12-15 | openai/gpt-oss-20b | `x-ratelimit-limit-requests` 100, `x-ratelimit-limit-tokens` 8000 |
| 2026-12-15 | qwen/qwen3.8-27b | `x-ratelimit-limit-requests` 100, `x-ratelimit-limit-tokens` 8000 |
| 2026-12-16, read by the run's first step, just after it started at 00:46 and before any pilot call | all three | remaining requests: gpt-oss-120b 75 of 100, gpt-oss-20b 99 of 100, qwen3.8-27b 92 of 100 |

So each model gets 100 requests per day and 8,000 tokens per minute. The day appears to be a
rolling 24-hour window (a retry-after of 864 s is 24 h / 100): one request seems to free up
every 14 min 24 s. The headers do not say this directly.

What this means for the pilot: it needed 40 calls on each answering model and 80 on the
judge, so it fit in one day only because the judge had 92 requests left. The judge makes
one call per answer on a single model, so it sets the pace of every larger run.

## Timing

`latency_ms` times only the attempt that succeeded. In `llm_client.chat`, the timer is reset
on every attempt, so waits between retries are not included. The reference's first 9 calls
took under 1 s; the other 31 took between 6.3 s and 7.2 s each. A steady 6.5 s inside a single
successful request looks like throttling on Groq's side under these limits. That is a
reading of the data, not a confirmed cause. Either way, the reference's latency in this
pilot is not representative of the model.

## Files

| File | What it holds |
| --- | --- |
| `manifest.json` | The experiment: split, judge, systems, call estimate, commit, and the two result files |
| `gptoss120b-default__run0.json` | The reference's 40 answers, with tokens, latency, finish reason and the judge's verdict |
| `gptoss20b-cautious-fewshot__run0.json` | The same for the candidate |
| `summary.json` | `summarize.py` output: pass rates, intervals, paired test, cost, criteria, recommendation |
| `summary.md` | The same summary as tables |
| `README.md` | This file |
