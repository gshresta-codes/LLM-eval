# Slice 1: Harness fixes (plan Week 1)

Fixes the issues a reviewer would hit first: a broken scorer, settings that can only be changed by editing code, results that don't say how they were produced, and a judge whose unreadable replies could count as passes.

## What changed

- **`exact_match` works.** The CLI offered it but `SCORERS` did not include it, so it raised an error. It now checks each `must_include` fact (or the `expected` answer when there is no rubric), either verbatim or by 80% content-word overlap. Any `must_not_say` phrase fails the item.
- **CLI flags** (all default to `config.py`): `--model`, `--prompt`, `--temperature`, `--max-tokens`, `--judge-model`, `--judge-mode {scale5,binary}`, `--no-rubric`, `--verdict-first`, `--threshold`, `--split`, `--slices`, `--run-name`, `--run-index`, `--no-cache`, `--out`.
- **Traceable results.** Every result file saves `run_name`, the full config including the system prompt text, and `git_commit` (sha plus a dirty flag). Each row also gets `slice`, `split` and token counts.
- **Judge.**
  - The prompt builder can include the item's rubric (`must_include` / `must_not_say`) and the RAG document.
  - It offers a 1-5 scale or a binary CORRECT/INCORRECT verdict, with reasoning before or after the verdict.
  - A cross-family judge is a flag away (`--judge-model openai/gpt-oss-120b`).
  - The judge always runs at temperature 0.
- **Strict parsing.** `parse_judge_reply` accepts `SCORE: 4`, `Score: 4/5`, `**SCORE:** 5` and `VERDICT: incorrect`. A reply with no verdict, or with conflicting verdicts, gets `score=None` and `parse_error` set, and **never counts as a pass**.
- **`llm_client.chat`.**
  - Retries with exponential backoff on 429 and 5xx errors and on connection or timeout errors, and honours `retry-after`.
  - Does not retry other errors.
  - Caches answers on disk, keyed by a hash of the model, messages, temperature, max tokens and run salt.
- `prompts.py`: named system prompts `default`, `minimal`, `cautious` and `none`.
- RAG items send their `context` with the question.
- The README usage section matches the code.

## Acceptance criteria

| # | Criterion | Verified by |
|---|---|---|
| 1 | `--scorer exact_match` runs and scores rubric facts / forbidden claims | `TestExactMatch` (5 tests) |
| 2 | `--model`, `--prompt`, `--temperature` and judge flags reach the API call | `test_cli_flags_map_to_config`, `test_run_saves_metadata_and_uses_model_prompt_temperature`, `test_llm_judge_path_uses_judge_settings` |
| 3 | Result file records config, system prompt, temperature and git commit | `test_run_saves_metadata_...` |
| 4 | Cross-family judge selectable | `test_threshold_and_judge_model` |
| 5 | Unparseable or conflicting judge replies never pass | `TestJudgeParsing`, `test_unparseable_never_passes` |
| 6 | Rate limits retried; other errors not; gives up after 5 tries | `TestClient` |
| 7 | Cache hit makes no API call; repeat runs cached separately | `test_cache_hit_skips_api_and_salt_separates` |
| 8 | A model error on one item is recorded and the run continues | `test_model_error_recorded_not_fatal` |
| 9 | Human scorer still works and re-prompts on bad input | `TestHuman` |

Suite: 30 tests, OK.

## Not in this slice

- `exact_match` matches `must_not_say` phrases literally. Slice 8 changes this once the dataset defines the rubric as meaning-level claims.

- The default judge is still Llama 3.3 70B. The agreement study (Slice 5) picks the final judge setup.
- Lint (`ruff`) runs in CI. It could not be run where this slice was built.
