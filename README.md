# Can a cheaper model replace Llama 3.3 70B? An LLM evaluation on Groq

**Result: pending the first full run.** This line will state the decision, with numbers and
95% confidence intervals, once the test set has been run (see [Status](#status)).

## The question

A team runs a customer-facing Q&A assistant on Llama 3.3 70B via Groq. They want to know:

1. Is a smaller, cheaper model (Llama 3.1 8B), or a stricter prompt, safe to ship?
2. Can an LLM judge replace manual review in CI?

An eval is needed because both are decisions that ride on quality differences too small
and too numerous to check by eye. The first version of this project scored one model on
20 trivia questions and got 20/20. That is a ceiling effect, not evidence: with n = 20
the 95% interval on the true pass rate still runs from about 84% to 100%, and nothing
could fail. This version is built to separate good systems from bad ones, and to show
the judge can be trusted.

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
| Cost and latency | p95 latency; cost per 1,000 queries | p95 under 2 s; cost cut of 50% or more |
| Stability | Pass-rate spread across 3 runs | Under 3 points |

**Decision rule:** ship the candidate (`llama8b-cautious-fewshot`) if it meets every bar;
otherwise keep the 70B reference and report which bar blocked it.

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
| llama8b-minimal | Llama 3.1 8B, minimal prompt |
| gptoss20b | gpt-oss-20b, a different family |
| llama70b-default | Llama 3.3 70B, the original prompt (the reference) |
| gptoss120b | gpt-oss-120b, the ceiling |
| llama70b-cautious | 70B with a prompt that checks premises and admits uncertainty |
| llama8b-cautious-fewshot | 8B with the cautious prompt and 2 examples (the candidate) |

Ablations on the reference: temperature 0.7, max tokens 128, no system prompt, a
cross-family judge, and pass thresholds 3, 4 and 5.

## Results

Pending. `summarize.py` produces the ranked table with 95% CIs, the system-by-slice
table, the paired McNemar test for 8B vs 70B, latency and cost, and the criteria check.

## Judge validation

Pending. The agreement study compares 6 judge setups against blind human labels on 150
answers (about a third of them failures): same-family vs cross-family judge, 1-5 scale vs
binary verdict, with and without the rubric, reasoning before or after the verdict. It
also measures self-preference, length bias and whether the judge passes answers that
copy the reference wording but add an error.

## Error analysis

Pending. Every 8B and 70B failure gets one of 8 categories (factual error, hallucinated
detail, accepted false premise, over-refusal, reasoning slip, instruction violation,
unfaithful to context, judge error).

## Limitations and next steps

- One annotator labels most answers; a second rater covers a 50-item overlap.
- Public benchmark items may be in the models' training data; the main claims rest on
  hand-written slices.
- English only; canada.ca figures will go out of date.
- Each new failure mode found should become 5-10 new items in the next dataset version.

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
python run_experiments.py --name pilot --split dev --runs 1 # pilot on the dev set
python run_experiments.py --name main --split test --runs 3 --ablations all
python summarize.py runs/main --out runs/main/summary.md  # add --prices prices.json for cost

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
cached in `.cache/answers/`, and rate-limited calls are retried. The 3-run test experiment
is about 8,400 calls (3,600 answers and 4,800 judge calls), or about 12,600 with
`--ablations all`; `--dry-run` prints the exact count. Groq's free tier allows 14,400
requests a day, so plan on two days.

For cost per 1,000 queries, create `prices.json` with USD per 1M tokens from Groq's
pricing page, for example `{"llama-3.1-8b-instant": {"input": 0.05, "output": 0.08}}`
(check current prices), and pass `--prices prices.json` to `summarize.py`.

### Single runs

```bash
python eval_runner.py --scorer exact_match                # no judge calls
python eval_runner.py --model llama-3.1-8b-instant --prompt cautious --few-shot
python eval_runner.py --judge-model openai/gpt-oss-120b --judge-mode binary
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
| Eval regression gate | PRs touching prompts, config, scorers or data; manual | Dev set at temperature 0 vs `baselines/dev.json`, plus judge canaries | Pass rate drops beyond the noise band, a must-pass item fails, or a canary fails |
| Weekly drift check | Mondays | Full test set vs last week's run | Pass rate drops beyond the noise band |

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
| `ci_gate.py`, `.github/workflows/` | CI regression gate, canaries, drift check |
| `dataset.json`, `canaries.json`, `dataset_schema.py` | Data, judge canaries, validator |
| `prompts.py`, `config.py`, `llm_client.py` | Prompts, defaults, Groq client with retry and cache |

## Status

| Done | To do (needs a Groq key and human time) |
| --- | --- |
| Harness, dataset, experiment runner, agreement and error-analysis tools, CI | Pilot on dev, full test run, 150 blind labels, error tagging, fill in this README |
