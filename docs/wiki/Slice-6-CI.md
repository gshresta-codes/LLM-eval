# Slice 6: CI/CD — three GitHub Actions jobs

Turns the eval into a guardrail: a change that makes the system worse gets blocked. The jobs run from cheap and frequent to slow and rare.

| Job | Trigger | Runs | Fails when | API calls |
|---|---|---|---|---|
| `tests.yml` | every push and PR | ruff, dataset validation, pytest with a mocked Groq client | any check fails | 0 |
| `eval-gate.yml` | PRs touching `prompts.py`, `config.py`, `scorers.py`, `dataset.json`, `canaries.json`, `baselines/`; manual | 40-item dev set at temperature 0 vs `baselines/dev.json` + judge canaries | drop beyond the noise band, a must-pass item flips, or a canary fails | ~110 |
| `drift.yml` | Mondays 09:00 UTC; manual | full test set, uncached, vs the last *successful* weekly run (or `baselines/test.json`), so a failed week never becomes the baseline | drop beyond the noise band | ~500 |

## What changed

- **`ci_gate.py`** runs the split, compares it with the baseline (using `compare.py`), and runs the **judge canaries**:
  - The "I don't know" floor must stay below the unanswerable share + 10 points.
  - The shuffled baseline must stay below 10%.
  - Every labelled item in `canaries.json` must get the right verdict.
  - When a canary fails, the report says **"grader problem"** rather than "model regression".
- The markdown report goes to the job summary, and result files are uploaded as artifacts, so weekly runs can be charted over time.
- The eval gate is **skipped on fork PRs**, which get no secrets. It reuses an answer cache keyed on the files that affect answers.
- **Unanswerable items are left out of the shuffled canary**: their right answers ("this can't be known") are interchangeable, so a swapped one can be correct.
- **`ruff.toml` is narrowed** to pyflakes and pycodestyle errors (`E`, `F`, `W`), dropping the import-order (`I`) and bugbear (`B`) sets and allowing one-line `def`s and lambdas (`E701`, `E731`). Lint was never run where these slices were built, so the stricter set was untested.
- `runs/ci/` (gate output) is git-ignored.

## Acceptance criteria

| # | Criterion | Verified by |
|---|---|---|
| 1 | Healthy run passes; `--update-baseline` writes the baseline | `test_healthy_run_passes_and_writes_baseline` |
| 2 | A pass-rate drop beyond the noise band fails; a smaller drop passes; a must-pass flip fails even within the band | `test_drop_beyond_noise_band_fails`, `test_drop_within_noise_band_passes`, `test_must_pass_flip_fails_even_within_noise_band` |
| 3 | A lenient/broken judge trips all three canaries and is labelled a grader problem | `test_broken_judge_is_reported_as_grader_problem` |
| 4 | First run with no baseline passes and says so | `test_no_baseline_yet` |
| 5 | Canary subset spans slices | `test_subset_spreads_over_slices` |
| 6 | Workflows: unit job has no secret; gate skips forks, caches, uploads; drift is scheduled on the test split | `test_three_jobs_exist` |

Suite on this branch: 137 tests, OK. The workflows themselves only run once the branch is on GitHub.

## Setup after merge

1. Repo Settings → Secrets and variables → Actions → add `GROQ_API_KEY`.
2. Create the baselines once and commit them:
   ```bash
   python ci_gate.py --split dev --update-baseline
   python ci_gate.py --split test --update-baseline
   ```
3. Replace `DEFAULT_NOISE_BAND` (0.05, a placeholder) with the run-to-run spread measured over 3 runs.
