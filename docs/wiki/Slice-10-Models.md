# Slice 10: Model migration and weekly model check

Groq shut down both Llama models this project was built on, on 2026-08-16 ([deprecations](https://console.groq.com/docs/deprecations)). The eval gate on PR #9 failed with `404 model_not_found` for `llama-3.3-70b-versatile`. This slice moves the project to models Groq still serves, makes a missing model stop a run straight away, and adds a weekly CI check for retired models.

## What changed

- **Same question, new models.** Reference `gpt-oss-120b`, candidate `gpt-oss-20b` with the cautious prompt and few-shot examples. Like the original pair, these are a small and a large model from one family; the 20B costs about half as much ($0.17 / $0.36 vs $0.33 / $0.71 per 1M input / output tokens, Groq list prices on 2026-12-12).

  | System | Model | Role |
  | --- | --- | --- |
  | gptoss20b-minimal | `openai/gpt-oss-20b` | Cheap small model, minimal prompt |
  | qwen27b | `qwen/qwen3.8-27b` | Different family, mid size (preview) |
  | gptoss120b-default | `openai/gpt-oss-120b` | The reference |
  | gptoss120b-high | `openai/gpt-oss-120b`, high reasoning effort | Ceiling |
  | gptoss120b-cautious | `openai/gpt-oss-120b` | Prompt variant |
  | gptoss20b-cautious-fewshot | `openai/gpt-oss-20b` | The candidate |

  The floor and shuffled baselines are unchanged. The max-tokens ablation is now 256, because 128 tokens leaves too little room for a reasoning model.
- **Judge.** The default judge is `qwen/qwen3.8-27b`, a different family from the reference and the candidate (it is the same model as the `qwen27b` system, whose row may carry self-preference). The agreement study compares it with the same-family judge, `gpt-oss-120b` (setups `qwen-*` and `gptoss-*`). The self-preference check now compares the gpt-oss judge with the Qwen judge.
- **Reasoning models.** These models reason before answering. `config.MODEL_PARAMS` sends `reasoning_effort: low` to gpt-oss and `none` to Qwen; a system can override it (the ceiling uses `high` with 4096 tokens). Any `<think>` block, including one cut off by the token limit, is stripped from replies, and answer and judge limits are 1024 tokens, Groq's default.
- **Fail fast.** A 404 or `model_not_found` raises `ModelUnavailable` on the first call, with no retries. Before, the gate recorded all 40 dev items as model errors and only crashed later, on the canaries. Now runs stop immediately, and the gate and experiment runner name the model and point to `check_models.py`.
- **Weekly model check.** `check_models.py` collects every model named in `config.py`, `systems.py` (systems, ablations and judge overrides) and `agreement.py` (judge setups). It compares them with Groq's served-model list and fails, listing each missing model and where it is used. With `--probe` it also sends each model a one-token request with its `MODEL_PARAMS`, so a model that still exists but rejects those parameters fails too. `model-check.yml` runs it with `--probe` on Mondays at 08:00 UTC, on PRs that change which models are used, and on demand: 1 + 4 API calls.

## Acceptance criteria

| # | Criterion | Verified by |
|---|---|---|
| 1 | No retired Llama model is configured; reference, candidate and judge are as above | `test_no_retired_llama_models_configured`, `test_eight_systems_from_plan`, `test_setup_matrix` |
| 2 | A retired model raises `ModelUnavailable` after one call, without retries | `test_retired_model_raises_without_retrying` |
| 3 | A run stops at the first unavailable model (target or judge) and writes no result file | `test_run_stops_at_first_unavailable_model`, `test_run_stops_when_judge_is_unavailable` |
| 4 | The gate fails with a clear message pointing to `check_models.py` | `test_gate_reports_unavailable_model` |
| 5 | Reasoning parameters are sent per model family, and `<think>` blocks are stripped | `test_reasoning_params_per_family`, `test_think_tags_stripped` |
| 6 | The model check passes when every model is served, and fails naming each missing model or each model that rejects its parameters (`--probe`) | `test_flags_missing_models`, `test_main_exit_codes`, `test_probe_flags_rejected_params` |
| 6b | The experiment runner exits 1 with the model name when a model is unavailable | `test_run_experiments_exits_on_unavailable_model` |
| 7 | The weekly workflow is scheduled and uses the API key secret | `test_weekly_workflow` |

Suite on this branch: 161 tests, OK.

**First CI run of the model check (PR #13):** it failed on `minimaxai/minimax-m2.7`, which Groq lists as a preview model with contact-sales pricing and doesn't serve to this key. That system was replaced by `gptoss120b-high`, a ceiling built from the reference model at high reasoning effort. Qwen passed the probe, confirming `reasoning_effort: none` is accepted.

## Open points

- **Qwen 3.8 27B is a Groq preview model**, which Groq says is for evaluation, not production. The weekly check catches its removal; the judge can fall back to `--judge-model openai/gpt-oss-120b`.
- **Groq's docs don't say whether reasoning tokens count against the token limit.** If answers come back empty or cut off on the first real run, raise `MAX_TOKENS` in `config.py`.  *Answered in Slice 13: they do; max_tokens covers reasoning and the answer together.*
- **The cost bar in `criteria.py` is "50% or more", and the gpt-oss list prices give about 49%.** Decide before the first test run whether to keep the bar; changing it after seeing results is what the criteria section warns against.  *Superseded by Slice 12: the cost bar is now 40% and prices live in config.py.*
