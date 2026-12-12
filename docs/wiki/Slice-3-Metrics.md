# Slice 3: Metrics, code-based checks and run comparison

The statistics the plan asks for, plus cheap deterministic checks and a LangSmith-style side-by-side comparison. Standard library only.

## What changed

**`metrics.py`**
- `pass_rate`
- `wilson_ci`
- `bootstrap_ci` (seeded)
- `paired_bootstrap_diff`
- `mcnemar` (exact two-sided binomial on the discordant pairs)
- `cohen_kappa` (`None` when undefined)
- `raw_agreement`
- `confusion_matrix` and `precision_recall_fail` (positive class = **fail**)
- `percentile` (q on a 0-100 scale)
- `latency_summary` (p50 / p95)
- `slice_breakdown`

**`checks.py`**
- `check_format` supports exactly the dataset's rule keys: `exact_bullets`, `max_bullets`, `max_words`, `max_sentences`, `must_include_words`, `forbidden_words`, `all_lowercase`, `no_commas`, `starts_with`, `ends_with`, `json`.
- `is_concise`: at most 2x the reference length, with a minimum allowance of 25 words.
- `detect_refusal`: a conservative regex. "I don't know the year, but it was 1867" is not a refusal.
- `run_checks(item, answer)`. A missing answer (a failed model call) fails every check.

**`compare.py BASE NEW`**
- Shows both pass rates with Wilson CIs, the delta, a paired McNemar test, per-slice deltas, regressions (pass→fail) and fixes.
- `--markdown` produces output for the GitHub job summary.
- `--fail-on-regression --noise-band --must-pass/--must-pass-from` gate a change; exit code 1 means the gate failed.

## Acceptance criteria

| # | Criterion | Verified by |
|---|---|---|
| 1 | CIs match hand-computed values (Wilson 20/20 = 83.9-100%) | `tests/test_metrics.py` |
| 2 | McNemar exact p, kappa (textbook 0.4 example), percentiles vs `statistics.quantiles` | `tests/test_metrics.py` |
| 3 | Every format rule key checked; unknown key raises | `tests/test_checks.py` |
| 4 | Refusal detector: positives, negatives, hedge-then-answer | `tests/test_checks.py` |
| 5 | `compare` lists flips, handles old result files without `slice`/`run_name` | `tests/test_compare.py` |
| 6 | Gate exit codes: drop beyond noise band → 1, must-pass flip → 1, otherwise 0 | `tests/test_compare.py` |

Suite on this branch: 111 tests, OK. It also works on the existing `results.json`: `python compare.py results.json results.json`.
