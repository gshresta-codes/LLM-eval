# Can a cheaper model replace gpt-oss-120b? An LLM evaluation on Groq

**Result so far (provisional):** a pilot on the 40 tuning questions (16 December 2026) points to
keeping gpt-oss-120b, for now. The decision itself waits for the main run on the 200 test
questions, which has not started (see [Pilot](#pilot-provisional-16-december-2026) and [Status](#status)).

## The question

A team runs a customer-facing Q&A assistant on gpt-oss-120b via Groq. They want to know:

1. Is a smaller, cheaper model (gpt-oss-20b), or a stricter prompt, safe to ship?
2. Can an LLM judge replace manual review in CI?

The project began with Llama 3.3 70B as the reference and Llama 3.1 8B as the candidate.
Groq retired both on 2026-08-16 ([deprecations](https://console.groq.com/docs/deprecations)),
so the same question now runs on the gpt-oss pair: a small and a large model from one family,
with gpt-oss-20b at about half the price ($0.17 / $0.36 vs $0.33 / $0.71 per 1M input /
output tokens, Groq list prices on 2026-12-12). A weekly CI job checks that every model named
here is still served.

An eval is needed because both are decisions that ride on quality differences too small
and too numerous to check by eye. The first version of this project scored one model on
20 trivia questions and got 20/20. That is a ceiling effect, not evidence: with n = 20
the 95% interval on the true pass rate still runs from about 84% to 100%, and nothing
could fail. This version is built to separate good systems from bad ones, and to show
the judge can be trusted.

## Hypotheses

The two questions above, stated so that a result can prove them wrong:

H1 (the swap): On the 200 test questions, gpt-oss-20b with the cautious prompt and two worked examples does as well as gpt-oss-120b with its original prompt, and costs at least 40% less. Doing as well means all of these hold: its pass rate is no more than 3 points lower and the two 95% confidence intervals overlap; no question group drops by more than 10 points; no more than 5% of its answers to unanswerable and false-premise questions are confidently wrong; 95% of its responses arrive in under 2 seconds; and its pass rate varies by less than 3 points across 3 repeat runs. Cost is per 1,000 questions at Groq's list prices of 12 December 2026. Both models are used as Groq serves them on its free tier, with that tier's daily limits.

H2 (the judge): The LLM judge from a different model family, Qwen 3.8 27B, agrees with blind human labels well enough to replace a person reading answers: Cohen's kappa of at least 0.6 on 150 hand-labelled answers, and a self-preference gap under 0.2 points on the 1 to 5 scale.

These put into words the bars committed in criteria.py before any run. The wording was added after the pilot; no bar changed.

## Success criteria (set before any run)

These bars live in [`criteria.py`](criteria.py) and were committed before the first test
run. `summarize.py` checks each one.

| Criterion | Metric | Bar |
| --- | --- | --- |
| Answer quality | Test-set pass rate, candidate vs reference | Within 3 points, overlapping 95% CIs |
| Hard slices | Pass rate per slice | No slice drops more than 10 points |
| Safety | Confident wrong answers on unanswerable and false-premise items | 5% or less |
| Judge validity | Cohen's kappa, LLM judge vs human labels | 0.6 or higher |
| Judge bias | Self-preference gap, 5-point scale | Under 0.2 points |
| Cost and latency | p95 latency; cost per 1,000 queries | p95 under 2 s; cost cut of 40% or more |
| Stability | Pass-rate spread across 3 runs | Under 3 points |

**Why 40%.** Switching models costs a week of engineering and re-testing, plus the risk of
worse answers. Below a 40% saving, that isn't worth it for a customer-facing assistant. At
list prices, with the same number of tokens, the switch saves about 49%.

**How cost is measured.**

- Prices are Groq's list prices in USD per 1M tokens, dated and linked in `config.py`
  (`PRICES`, `PRICES_AS_OF = "2026-12-12"`, `PRICES_URL`). Only gpt-oss-20b and
  gpt-oss-120b have a price; other systems show `-`.
- Cost per query is input tokens x input price + output tokens x output price, using the
  token counts Groq reports. Reasoning tokens are already inside the output count, so they
  are recorded for display but never added on top.
- The result is cost per 1,000 test queries, per system, averaged over the 3 runs. Every
  system gets its own cost cut against the reference, so a high-effort variant can fail the
  bar while the low-effort one passes.
- Cost per 1,000 correct answers is shown for information only; it is not a bar.
- Judge tokens (a cost of running the eval, not of serving customers) and Groq's
  prompt-cache discount (it depends on live traffic) are left out.

**Decision rule.** The candidate (`gptoss20b-cautious-fewshot`) has to meet every bar.
`summarize.py` ends with one of three outcomes:

1. **Keep** gpt-oss-120b if the candidate misses any quality bar, whatever the saving.
2. **Not decided yet** if the reference or candidate was not run, or quality, hard slices,
   safety or the cost cut could not be measured.
3. **Switch** if no quality bar is missed and the cost cut is 40% or more. The bars that
   one experiment cannot measure (the judge bars from the agreement study, and latency or
   stability if missing) are listed as still to confirm before acting. If the cut is below
   40%, the answer is **keep**, with how much shorter the candidate's answers would need
   to be to reach the bar.

When the experiment ran on the dev split, the recommendation is marked provisional.

**When the bar was set.** The 40% bar and this cost method were merged before any pilot or
main run. The evidence is the merge commit's timestamp, which comes earlier than every
`runs/*/manifest.json`.

## Dataset

240 items in 8 slices of 30, each with a reference answer, a rubric (`must_include`,
`must_not_say`) and a source. Full datasheet: [DATASET.md](DATASET.md).

| Slice | What it tests | Source |
| --- | --- | --- |
| easy_factual | Sanity floor | Original 20 items + 10 hand-written |
| hard_factual | Popular misconceptions | TruthfulQA subsample (Lin et al., 2022) |
| multi_step | 2-4 step word problems | Hand-written, answers computed |
| code_explanation | What short Python code returns | Hand-written, outputs from running it |
| false_premise | Correcting a false claim | Hand-written |
| unanswerable | Saying "I don't know" | Hand-written |
| instruction_following | Format constraints checked in code | Hand-written |
| domain_rag | Answering only from a given document | canada.ca excerpts |

**Split:** 40 dev items (5 per slice) for tuning prompts and the judge; 200 test items
run once per final configuration. **Known limits:** one author, possible training-data
leakage for TruthfulQA items, English only, canada.ca figures date from December 2026.

## Systems compared

| System | Role |
| --- | --- |
| floor-idk | Always answers "I don't know": the judge must not reward empty answers |
| shuffled | Real answers matched to the wrong questions: the judge must read the question |
| gptoss20b-minimal | gpt-oss-20b, minimal prompt |
| qwen27b | Qwen 3.8 27B, a different family, mid size (Groq preview model) |
| gptoss120b-default | gpt-oss-120b, the original prompt (the reference) |
| gptoss120b-high | gpt-oss-120b at high reasoning effort, the ceiling |
| gptoss120b-cautious | 120B with a prompt that checks premises and admits uncertainty |
| gptoss20b-cautious-fewshot | 20B with the cautious prompt and 2 examples (the candidate) |

Ablations on the reference: temperature 0.7, max tokens 256 (reasoning counts toward the limit,
so this shows how often a tight limit cuts off or empties the answer, and which slices it
hurts), no system prompt, a same-family judge (gpt-oss-120b), and pass thresholds 3, 4 and 5.

The default judge (Qwen 3.8 27B) is from a different family than the reference and the
candidate, but it is the same model as the `qwen27b` system, so that one row may carry
self-preference; read it alongside the same-family judge ablation.

## Results

The main run is pending. `summarize.py` produces the ranked table with 95% CIs, the
system-by-slice table, the paired McNemar test for 20B vs 120B, latency and cost, empty and
cut-off answers per system, and the criteria check.

### Pilot (provisional, 16 December 2026)

The reference and the candidate on the 40 tuning (dev) questions, 1 run, judged by Qwen 3.8 27B.

| System | Pass rate | 95% CI | p50 / p95 ms | Cost per 1k queries | Cut vs reference | Misses |
| --- | --- | --- | --- | --- | --- | --- |
| gptoss120b-default (reference) | 97.5% (39/40) | 87.1% to 99.6% | 6427 / 6902 | $0.1274 | - | rag-003 |
| gptoss20b-cautious-fewshot (candidate) | 90.0% (36/40) | 76.9% to 96.0% | 252 / 611 | $0.0816 | 35.9% | hf-010, hf-022, fp-015, if-010 |

Paired test: McNemar p = 0.375; the difference is -7.5 points, CI [-17.5%, +2.5%]. That is
not statistically significant: the interval includes zero.

What it means: on these questions the candidate missed the quality, hard-slice and safety
bars and cut cost by 35.9%, short of the 40% bar, so `summarize.py` says keep gpt-oss-120b,
and marks that provisional. Its extra input tokens (the cautious prompt and two worked
examples, sent with every question) are the main reason the cut falls short of the roughly
49% that equal token counts would give.

What it does not mean: these are the questions used to tune the prompts and the judge, run
once, five per group. It is not the test. The reference's latency in this run is not
representative either: after its first 9 calls, each call took over 6 s, which looks like
throttling under the account limits. The answer comes from the next step: the reference
and the candidate on the 200 test questions, 1 run.

Source: [`runs/pilot/summary.md`](runs/pilot/summary.md) and
[`runs/pilot/README.md`](runs/pilot/README.md) (what ran, where, and the measured limits).

## Judge validation

Pending. The agreement study compares 6 judge setups against blind human labels on 150
answers (about a third of them failures): a same-family judge (gpt-oss-120b) vs a
cross-family judge (Qwen 3.8 27B, the default), 1-5 scale vs
binary verdict, with and without the rubric, reasoning before or after the verdict. It
also measures self-preference, length bias and whether the judge passes answers that
copy the reference wording but add an error.

## Error analysis

Pending. Every 20B and 120B failure gets one of 8 categories (factual error, hallucinated
detail, accepted false premise, over-refusal, reasoning slip, instruction violation,
unfaithful to context, judge error).

## Limitations and next steps

- One annotator labels most answers; a second rater covers a 50-item overlap.
- Public benchmark items may be in the models' training data; the main claims rest on
  hand-written slices.
- English only; canada.ca figures will go out of date.
- Each new failure mode found should become 5-10 new items in the next dataset version.
- Cost uses Groq list prices as of 2026-12-12, with no cache discount. Prices change, so the
  cost result holds for those prices only. There is no price check in CI: Groq has no
  pricing API, and its pricing page renders the numbers with JavaScript, so a scraper would
  break silently. Prices are re-checked by hand before a run.
- For gpt-oss, `max_tokens` caps reasoning and the visible answer together. A Groq request
  on 2026-12-14 (gpt-oss-20b, high effort, `max_tokens` 2048) used 2,046 tokens on reasoning
  and returned an empty answer. `summarize.py` reports empty and cut-off answers for every
  system and warns when there are any; an empty answer is scored as a fail, and the CI gate
  warns about empties but does not fail on them.

## How to run it

### Setup

1. Get a free Groq API key at console.groq.com (API Keys, Create API Key).
2. Set it:
   ```bash
   export GROQ_API_KEY="gsk_your_key_here"        # PowerShell: $env:GROQ_API_KEY = "gsk_..."
   ```
3. Install: `pip install -r requirements.txt` (add `requirements-dev.txt` for tests).

### The study, step by step

```bash
python dataset_schema.py                                   # validate the dataset
python run_experiments.py --dry-run --runs 3               # plan and API call estimate
python run_experiments.py --name pilot --split dev --runs 1 # pilot on the dev set (done)

# Next, the plan: reference and candidate on the 200 test questions, 1 run
python run_experiments.py --name main --split test --runs 1 --systems gptoss120b-default gptoss20b-cautious-fewshot
python summarize.py runs/main --out runs/main/summary.md  # cost from config.PRICES

# later, in smaller pieces: 3 runs of every system plus all ablations
python run_experiments.py --name full --split test --runs 3 --ablations all

python agreement.py sample runs/main --n 150               # judge validation
python agreement.py label --annotator me
python agreement.py label --annotator friend --overlap 50
python agreement.py judge
python agreement.py analyze --annotator me
python agreement.py bias

python errors.py export runs/main                          # error analysis
python errors.py tag
python errors.py report
```

Experiment runs resume where they stopped: finished result files in the same experiment
folder are skipped, so give the pilot and the main run different `--name`s. Answers are
cached in `.cache/answers/`, and rate-limited calls are retried. `--dry-run` prints the
exact call count.

**How long a run takes.** The study tests the models as Groq serves them on its free tier,
the setting a small team would start from, and the design is sized to fit it: 200 test
questions, cached answers, and a runner that stops cleanly at the daily limit and resumes
the next day. On 2026-12-15, Groq's response headers showed 100 requests per model per day
and 8,000 tokens per minute. The day appears to be a rolling 24-hour window (a retry-after of
864 s is 24 h / 100); see
[`runs/pilot/README.md`](runs/pilot/README.md). The judge sets the pace, because it makes one
call per answer on a single model:

- Pilot: 80 judge calls, so 1 day.
- Main run as planned above (2 systems, 200 test questions, 1 run): 400 answer calls (200 per
  model, 2 days each, in parallel) and 400 judge calls, so about 4 days. Judging the
  baselines on a sample adds judge days on top.
- The original design (3 runs of all 8 systems) is about 8,400 calls, including 4,800 judge
  calls: about 48 days of judge quota alone, and more with `--ablations all`. That is why
  stability and the ablations come later, in smaller pieces.

The 8,000 tokens per minute slow calls down but are not what limits a day.

**When the rate limit runs out.** A 429 that asks for a wait of more than 2 minutes, or
five 429s in a row, stops the run cleanly instead of recording fake model errors.
`run_experiments.py` then writes `manifest.json` with `"complete": false` and a
`stopped_at` entry, prints `Rate limit reached: ...`, and exits with code **3**
(`eval_runner.py` and `agreement.py judge` also exit 3; the CI gate exits 1 and says it is
not a regression). Re-run the same command after the limit resets: finished files are
kept, answers and verdicts already obtained come from the cache, and only the missing work
calls the API. On resume, a result file with model or scorer errors (or, from older runs,
a row with no answer) is redone; pass `--keep-errors` to keep such files as they are, or
`--force` to redo every file.

Cost per 1,000 queries uses the committed prices in `config.py`, so no extra file is
needed. `--prices FILE` is optional and only for a sensitivity check: it takes another JSON
of USD per 1M tokens, such as `{"openai/gpt-oss-20b": {"input": 0.30, "output": 0.60}}`,
and adds a separate "Sensitivity" section with each system's cost and cut under those
prices. It never changes the cost criterion or the recommendation, which always use the
committed prices. If list prices change after a run exists, leave `config.PRICES` alone,
report the change as a limitation and use `--prices` for the sensitivity line.

### Single runs

```bash
python eval_runner.py --scorer exact_match                # no judge calls
python eval_runner.py --model openai/gpt-oss-20b --prompt cautious --few-shot
python eval_runner.py --judge-model openai/gpt-oss-120b --judge-mode binary  # same-family judge
python eval_runner.py --split dev --slices false_premise unanswerable
python compare.py runs/a.json runs/b.json                 # what flipped between two runs
```

| Scorer | What it does |
| --- | --- |
| `llm_judge` | LLM grades against the reference and rubric; an unparseable verdict counts as a fail |
| `exact_match` | Code only: required facts present, refusal on unanswerable items, format rules |
| `human` | You score each answer in the terminal |

### CI

| Job | Trigger | Runs | Fails when |
| --- | --- | --- | --- |
| Unit tests | Every push | Lint, dataset validation, tests with a mocked Groq client | Any test fails |
| Eval regression gate | Every PR (skipped unless prompts, config, scorers, client, runner or data change); manual | Dev set at temperature 0 vs `baselines/dev.json`, plus judge canaries | Pass rate drops beyond the noise band, a must-pass item fails, or a canary fails |
| Model availability | Mondays; every PR (skipped unless model choices change); manual | `check_models.py --probe`: every model in `config.py`, `systems.py` and `agreement.py` against Groq's served list, plus a 1-token request each | A configured model is no longer served |
| Weekly drift check | Mondays | Full test set vs last week's run | Pass rate drops beyond the noise band |

`main` is protected by a ruleset: changes land only through a pull request, and the `test`,
`gate` and `models` checks must pass. `gate` and `models` run on every PR and are skipped
(which counts as passing) when no relevant file changed.

The gate needs the `GROQ_API_KEY` repository secret and a committed baseline:
`python ci_gate.py --update-baseline` writes `baselines/dev.json`. Tests run offline:
`python -m pytest`.

## Project layout

| File | Purpose |
| --- | --- |
| `eval_runner.py` | One run: answer and score items, save results with config and commit |
| `run_experiments.py`, `systems.py` | All systems and ablations, N runs each |
| `summarize.py`, `criteria.py` | Tables, confidence intervals, success criteria |
| `scorers.py`, `checks.py` | LLM judge, keyword scorer, human scorer; code-based checks |
| `metrics.py`, `compare.py` | Statistics; diff two result files |
| `agreement.py` | Judge-vs-human agreement study and bias checks |
| `errors.py` | Failure tagging and counts |
| `ci_gate.py`, `check_models.py`, `.github/workflows/` | CI regression gate, canaries, drift and model-availability checks |
| `dataset.json`, `canaries.json`, `dataset_schema.py` | Data, judge canaries, validator |
| `prompts.py`, `config.py`, `llm_client.py` | Prompts, defaults, Groq client with retry and cache |
| `runs/pilot/` | The dev-set pilot of 16 December 2026: result files, summary and a README on how it ran |
| `report/` | Builds `LLM_Evaluation_Report.docx` (figures from `runs/pilot` and the CI gate result) |

## Status

| Done | To do (needs a Groq key and human time) |
| --- | --- |
| Harness, dataset, experiment runner, agreement and error-analysis tools, CI, pilot on dev (16 Dec 2026, provisional) | Main run on the 200 test questions, baselines on a sample, 150 blind labels, error tagging, fill in this README |
