# Slice 13: Empty answers, the token limit, and the max-tokens ablation

## Goal
Before the pilot run, make empty and cut-off answers visible. For each system, `summarize.py` reports how many answers came back empty and how many hit the token limit (`finish_reason: "length"`), and warns when any system has an empty answer. The CI gate gets the same warning, without failing. The `abl-max256` ablation is kept, but its description, the README and the report now say what it really measures on a reasoning model. This is for whoever reads the pilot and main-run results: a pass-rate drop caused by blank answers must not be mistaken for a drop in answer quality.

## Scope
In scope: `llm_client.py` (`ChatResult.finish_reason`, `chat`), `eval_runner.py` (row field and one log line), `metrics.py` (two small row helpers), `summarize.py`, `ci_gate.py`, `systems.py` (the `abl-max256` description only), `tests/fakes.py` (an optional `finish_reason` argument, added without changing the default), the new `tests/test_empty_answers.py`, `README.md`, `report/layout.py`, the rebuilt `LLM_Evaluation_Report.docx`, `docs/wiki/Slice-13-Empty-Answers.md`, `docs/wiki/Home.md`, and one-line wording fixes in `docs/wiki/Slice-4-Experiments.md:59`, `docs/wiki/Slice-9-README.md:13`, `docs/wiki/Slice-10-Models.md:44` and `docs/wiki/Slice-12-Cost-Bar.md:45`.

Out of scope:
- Any change to `criteria.py`. Empty answers are reported, not a new bar. No bar value, `QUALITY_BARS`, `MUST_MEASURE` or the recommendation rules change.
- Any change to `config.MAX_TOKENS` (1024), `config.MODEL_PARAMS`, or the `max_tokens` or `reasoning_effort` of any system or ablation. The ablation's id and its value of 256 stay the same.
- Failing the CI gate on empty answers. The gate only warns (see Req 9).
- Retrying, re-asking or re-scoring empty answers. An empty answer is a real result and is scored like any other answer. The judge sees an empty response and fails it.
- Judge-side empties. The judge calls in `scorers.py` also go through `chat` with `max_tokens=1024`. An empty judge reply is already an unparseable verdict, which counts as a fail and shows in the scorer's reason. Counting those is left for later (see Open questions).
- Running any experiment. This slice runs no pilot and no main run.

## Findings that shape the design
1. **`max_tokens` covers reasoning and the answer together on gpt-oss.** A real Groq request on 2026-12-14 sent openai/gpt-oss-20b, with `reasoning_effort: "high"` and `max_tokens: 2048`, a simple train-time question. It returned `usage.completion_tokens = 2048` and `completion_tokens_details.reasoning_tokens = 2046`, message keys `[content, reasoning, role]`, and `content: ""`. So the cap is shared, and a long reasoning step can use all of it and leave the visible answer empty. The same request confirms slice 12's cost formula: reasoning is inside `completion_tokens`. That was slice 12's Open question 1, which is now settled.
2. **gpt-oss returns its reasoning in a separate field.** `message.reasoning` holds the reasoning and `message.content` holds only the answer. `chat` reads `content` only, so on gpt-oss an empty `content` gives `ChatResult.text == ""`. For Qwen, `<think>` blocks inside `content` are stripped by `_THINK`, including a block cut off by the limit, which also leaves `""`. "Empty" therefore means `text == ""` after stripping, which is what `row["actual"]` already holds.
3. **`finish_reason` is not captured today.** `chat` reads `response.choices[0].message.content` and `response.usage` only. `ChatResult` has no `finish_reason`, rows have no such field, and `FakeGroq` builds choices with no `finish_reason` attribute. Groq's chat completions API follows OpenAI's format, where `choices[0].finish_reason` is `"stop"`, `"length"` or `"tool_calls"`. The 2026-12-14 request is expected to have returned `"length"`, but the evidence above does not record it (see Open question 4).
4. **Cache and keys.** `AnswerCache.put` stores `asdict(ChatResult)`, and `get` does `ChatResult(**data)`. A new field with a default of `None` therefore loads from old files with no change. `cache_key` does not depend on `ChatResult`, so its keys do not change. `tests/test_cost.py` already pins the pre-slice key in `PRE_SLICE_KEY`.
5. **Model-error rows.** `eval_runner` writes `actual: None`, `tokens: None` and `error_kind: "model_error"` for them. Scorer-error rows keep their real `actual`. The fixed answers of the floor and shuffled baselines are real strings. `run_experiments.py:156` builds the shuffled baseline from every reference row whose `actual is not None`, so an empty reference answer can be passed on to the shuffled system. It is then counted there too, which is correct.
6. **What `abl-max256` is for.** `systems.py:51` describes it as "Max tokens 256: does truncation hurt explanation slices?". Slice 4 added it at 128 tokens for the Llama models. Slice 10 raised it to 256 "because 128 tokens leaves too little room for a reasoning model", and its open point said Groq's docs did not say whether reasoning counts against the limit. The README lists it as "max tokens 256", and `report/layout.py:364` calls it "a shorter answer limit". It runs on gpt-oss-120b at the default effort, `"low"`. `tests/test_experiments.py:130` asserts that 256 reaches the API. The ablation exists to show what a tight output limit does to quality, slice by slice, especially on slices that need longer answers (`multi_step`, `code_explanation`).

## Decision on `abl-max256`
**Keep it, with the same id and the same 256, and document what it measures: how often a tight `max_tokens` cuts off or empties the answer when reasoning shares the limit, and which slices lose pass rate because of it.**

The reasons:
1. **No value of `max_tokens` gives a "short answers only" ablation on gpt-oss.** Groq has no answer-only limit. Any cap is shared with reasoning, so 512 or 1024 measures the same mix of blanks and cut-off text as 256, just less of it, and there is no principled number to pick. A true "short answers" ablation would need a prompt instruction ("answer in under N words"). That is a different experiment and not what this id says.
2. **The question it asked is still the right question.** "Does truncation hurt explanation slices?" is what a team would want to know before lowering `max_tokens` to save money or latency. On a reasoning model, the honest answer includes "some answers come back blank". With Req 6's per-system and per-slice counts, the ablation's pass-rate drop splits into empty answers, cut-off answers with some text, and full answers. That makes the result readable instead of misleading.
3. **Stability.** The id, the value, the API-call estimate in the README, `test_ablation_overrides`, and the slice 4 and slice 10 wiki history all stay valid. No experiment has run yet, so a change would cost nothing in results. It would still add churn without measuring anything better.
4. **Low effort keeps it informative.** At `"low"` effort the 120B reference usually reasons briefly, so 256 is expected to leave short factual answers intact and to bite on longer ones. That gives a slice-dependent result, not a wall of blanks. If the pilot shows that it empties nearly every answer, the documented reading still holds (see Open question 2).

The only code change for this decision is the description string in `systems.py`, which `check_models.py` and the tests do not read: `"Max tokens 256, reasoning included: how often a tight cap cuts off or empties the answer, and which slices it hurts"`.

## Requirements
1. **Recording `finish_reason`.** `ChatResult` gains `finish_reason: str | None = None`, as its last field. `chat` sets it from `getattr(response.choices[0], "finish_reason", None)`. Every other field is set exactly as before. A cache file written before this slice has no `finish_reason` field and loads with `None`. `cache_key` and its inputs are unchanged.
2. **The row field.** `eval_runner` adds `"finish_reason": <value>` to a successful row only when the value is not `None`. A missing key means "not recorded". This covers old rows, old cache entries, fixed answers and fakes that do not set it. Model-error rows are unchanged. `row["tokens"]` is unchanged.
3. **The run log.** When the reply text is empty, `run_eval` prints `  ! Empty answer (finish_reason: <value or "not reported">)` after the response line, unless `quiet` is set. Nothing else in the log changes.
4. **Row helpers in `metrics.py`.**
   - `is_empty_answer(row) -> bool` is True when `row.get("error_kind") != "model_error"`, `row.get("actual")` is a `str`, and `row["actual"].strip() == ""`. It is False for model-error rows and for `actual is None`.
   - `answer_health(rows) -> dict` returns `{"answered", "empty", "finish_reason_rows", "hit_token_limit", "empty_by_slice"}`:
     - `answered`: rows that are not model errors and have `actual` not `None`.
     - `empty`: rows where `is_empty_answer` is True.
     - `finish_reason_rows`: answered rows that carry a `finish_reason`.
     - `hit_token_limit`: rows with `finish_reason == "length"`, or `None` when `finish_reason_rows == 0`.
     - `empty_by_slice`: `{slice: count}` for slices with at least one empty answer, using `row_slice`.
5. **Per-system stats.** `system_stats` adds `"answers": {**answer_health(rows), "max_tokens": ...}`, pooled over all runs. `max_tokens` is the run config's `max_tokens`, or `None` when it is missing or the model is a `baseline:` one. No existing key of `system_stats` changes value.
6. **The markdown section.** `render` adds `## Empty and cut-off answers` after the cost section, and after the sensitivity section when there is one, before `## Pass rate by slice`. The table is:

   | System | Max tokens | Effort | Answers | Empty | Hit token limit | Empty by slice |

   - `-` stands for `None`.
   - Empty by slice is written as `code_explanation 3, multi_step 2`, sorted by slice name, or `-`.
   - Below the table, a fixed note says: "Empty means the visible answer was blank after any reasoning was removed; model errors are not counted. Hit token limit counts answers where Groq returned finish_reason "length"; - means it was not recorded. For gpt-oss, max_tokens covers reasoning and the answer together, so a long reasoning step can leave the answer empty. An empty answer is scored as a fail."
7. **The warning.** When any system has `empty > 0`, `render` puts one line as the next paragraph after the `Split: ...` header line (a blank line, then the warning): `Warning: empty answers in <k> system(s): <sid> (max_tokens <m>): <empty> of <answered>; ... See "Empty and cut-off answers".` Systems are listed in ranked order. `(max_tokens <m>)` is left out when `max_tokens` is `None`. `main` also writes the same line to stderr. With no empty answers, there is no warning line and nothing goes to stderr.
8. **`summary.json`.** Each `systems[sid]` has the `answers` block from Req 5. At the top level, `"empty_answers": {"total": <sum of empty>, "systems": {sid: empty for systems with empty > 0}, "warning": <the Req 7 line or None>}`. `criteria`, `recommendation`, `prices` and `cost` blocks are unchanged for the same input.
9. **CI gate: warn, do not fail.** `run_gate` adds `"answers": answer_health(current["results"])` to the report, for the gate's own run only, not the canaries. When `empty > 0`:
   - `render` adds, as the next paragraph after the verdict line (a blank line, then the warning): `Warning: <empty> of <answered> answers came back empty (<hit_token_limit> hit the token limit). Empty answers are scored as fails, so a drop in pass rate may come from the token limit rather than answer quality.` The part in parentheses is left out when `hit_token_limit` is `None`.
   - `main` prints `::warning::` followed by the same text, as a GitHub annotation.
   - `report["ok"]`, `report["failures"]` and the exit code do not change.

   The gate's job is regression detection against a committed baseline. Failing on empties would add a bar that `criteria.py` does not have. The empties also already count as fails in the pass rate, so a real regression still fails the gate. The warning tells the reader why.
10. **The ablation description.** `systems.get_system("abl-max256").role` is the string in "Decision on `abl-max256`". The id, model, `overrides == {"max_tokens": 256}`, `prompt` and `few_shot` are unchanged.
11. **No bar changes.** `criteria.py` is byte-for-byte unchanged. For an experiment with empty answers, the "Success criteria" rows and the recommendation are identical to those for the same rows with the empty answers replaced by non-empty failing answers.
12. **README.**
    - The ablation line in "Systems compared" reads: "Ablations on the reference: temperature 0.7, max tokens 256 (reasoning counts toward the limit, so this shows how often a tight limit cuts off or empties the answer, and which slices it hurts), no system prompt, a same-family judge (gpt-oss-120b), and pass thresholds 3, 4 and 5."
    - "Limitations and next steps" gains a bullet: "For gpt-oss, `max_tokens` caps reasoning and the visible answer together. A Groq request on 2026-12-14 (gpt-oss-20b, high effort, `max_tokens` 2048) used 2,046 tokens on reasoning and returned an empty answer. `summarize.py` reports empty and cut-off answers for every system and warns when there are any; an empty answer is scored as a fail, and the CI gate warns about empties but does not fail on them."
    - The "Results" paragraph mentions "empty and cut-off answers per system" in the list of what `summarize.py` produces.
13. **Word report.** `report/layout.py` changes as follows, and `LLM_Evaluation_Report.docx` is rebuilt with `python3 report/build_report.py`:
    - Line 364: "a shorter answer limit" becomes "a tight token limit (which covers the model's reasoning as well as its answer)", in brackets so the list still reads as four variations.
    - Limitations: a new bullet, "For these models the token limit covers hidden reasoning as well as the answer, so a long reasoning step can leave the answer empty. The summary counts empty and cut-off answers for every system."
    - "How it is built": "thirteen" becomes "fourteen", and "205 offline tests" becomes the new total.

    Each new string sits in one plain run (no `**bold**`). Slice 12's checked strings stay.
14. **Wiki.**
    - `docs/wiki/Slice-13-Empty-Answers.md` follows the format of `Slice-12-Cost-Bar.md`: a title line, an intro, "## What changed" (including the 2026-12-14 finding and the `abl-max256` decision with its reason), "## Acceptance criteria" (a table naming every `test_a*` method in `tests/test_empty_answers.py` in backticks) and "## Open points". `Home.md` adds `- Slice 13: [[Empty answers and the token limit|Slice-13-Empty-Answers]] (max_tokens includes reasoning; empty and cut-off answers reported per system)`. The page name matches `scripts/sync_wiki.py`'s `^Slice-(\d+)-[\w-]+\.md$`.
    - Wording fixes, where each line keeps its text up to the italic note:
      - `Slice-4-Experiments.md:59` ends with `*Superseded by Slice 12: prices now live in config.py; no prices.json is needed.*`
      - `Slice-9-README.md:13` ends with the same note.
      - `Slice-10-Models.md:44` gains `*Answered in Slice 13: they do; max_tokens covers reasoning and the answer together.*`
      - `Slice-12-Cost-Bar.md:45` gains `*Confirmed in Slice 13 by a request on 2026-12-14: reasoning is inside completion tokens.*`
      - `Slice-10-Models.md:45`, which is about the bar, is left alone.

## Acceptance criteria
All tests are offline, in the new file `tests/test_empty_answers.py`. Client and runner tests use `tests.fakes.FakeGroq`. `FakeGroq(replies, usage=None, finish_reason=None)` takes `finish_reason` as a string or as a `kwargs -> str | None` callable. When it is `None`, the choice has no `finish_reason` attribute, exactly as before. Summary tests reuse `write_experiment` and `rows` from `tests/test_cost.py` (import them; do not copy), and add rows with chosen `actual`, `error_kind` and `finish_reason`, plus `max_tokens` in the run config where needed.

| # | Check | Req |
|---|---|---|
| A1 | `FakeGroq(lambda kw: "", finish_reason="length")`: `chat(...)` returns `text == ""` and `finish_reason == "length"`. `FakeGroq(lambda kw: "<think>still thinking", finish_reason="length")` also gives `text == ""`. With the default fake, `finish_reason is None`. | 1 |
| A2 | `run_eval` with a `"length"` fake writes `row["finish_reason"] == "length"` and `row["actual"] == ""`. With the default fake, the row has no `finish_reason` key and `row["tokens"] == {"prompt": 10, "completion": 5}`. With `quiet=False` and an empty reply, the captured stdout contains `! Empty answer (finish_reason: length)`. | 2, 3 |
| A3 | A cache round-trip keeps `finish_reason`. A cache file without the field, as written by slice 12 (with `reasoning_tokens`) or before it (without), loads with `finish_reason is None`. `llm_client.cache_key(...)` for the request in `tests/test_cost.py` still equals `PRE_SLICE_KEY`. | 1 |
| A4 | `metrics.is_empty_answer`: True for `actual` of `""` and `"  \n"`. False for `"Paris"`, for `actual: None`, and for a `model_error` row. `answer_health` on 1 model-error row, 2 empty rows (`code_explanation`, one with `finish_reason: "length"`), 1 non-empty `"length"` row and 1 non-empty row with no `finish_reason` gives `answered 4, empty 2, finish_reason_rows 2, hit_token_limit 2, empty_by_slice {"code_explanation": 2}`. Rows with no `finish_reason` at all give `hit_token_limit is None`. | 4 |
| A5 | Summary with the reference (no empties, `max_tokens` 1024) and `abl-max256` (`max_tokens` 256, 2 runs, with 1 and 2 empty answers): `summary["systems"]["abl-max256"]["answers"]` has `empty == 3`, `max_tokens == 256`, and the right `answered`. The markdown has `## Empty and cut-off answers`, the table header from Req 6, a row for `abl-max256` showing `256` and `3`, and the fixed note's "max_tokens covers reasoning and the answer together". A system whose rows have no `finish_reason` shows `-` in "Hit token limit". | 5, 6 |
| A6 | The same experiment: the next paragraph after the `Split:` line (after one blank line) starts with `Warning: empty answers in 1 system(s): abl-max256 (max_tokens 256): 3 of`. `summary["empty_answers"] == {"total": 3, "systems": {"abl-max256": 3}, "warning": <that line>}`. `summarize.main([folder])` writes the warning to stderr. An experiment with no empty answers has no `Warning: empty answers` in the markdown, nothing on stderr, and `summary["empty_answers"]["warning"] is None`. | 7, 8 |
| A7 | A `model_error` row (`actual: None`) is not counted as empty, and a floor-idk system ("I don't know.") has `empty == 0`. A shuffled-style system with `model: "baseline:shuffled"` that has one `""` answer counts it, with `max_tokens` shown as `-`. | 4, 5 |
| A8 | No bar changes: `criteria.py`'s text is unchanged (its SHA-256 equals the hash taken on the pre-slice file, hard-coded in the test). For a candidate experiment, `summary["criteria"]` and `summary["recommendation"]` are equal whether two failing candidate answers are `""` or `"Wrong."`. | 8, 11 |
| A9 | CI gate, warn only: with a fake that returns `""` for `Easy 1?` with `finish_reason="length"`, `--skip-canaries` and no baseline, `run_gate` returns code 0 and `report["answers"]["empty"] == 1`. In `ci_gate.render(report)`, the next paragraph after the verdict line (after one blank line) starts with `Warning: 1 of 8 answers came back empty (1 hit the token limit)`. `main` (with `GROQ_API_KEY` patched in the environment) prints `::warning::`. With a baseline from a healthy run, the same empty answer gives the same `failures` as a `"No idea."` answer: the code and failures are unaffected by the warning. A healthy run has no `Warning:` line. | 9 |
| A10 | `systems.get_system("abl-max256")`: the role contains "reasoning included" and "empties the answer", `overrides == {"max_tokens": 256}`, and `model == "openai/gpt-oss-120b"`. `test_ablation_overrides` is unchanged and passes. | 10 |
| A11 | README contains "max tokens 256 (reasoning counts toward the limit", "caps reasoning and the visible answer together", "2,046" and "empty and cut-off answers". `report/layout.py` contains "(which covers the model's reasoning as well as its answer)" and "fourteen", and no longer contains "a shorter answer limit". | 12, 13 |
| A12 | Word report: `build_report.build(...)` with placeholder images (as in `tests/test_cost.py` A16) gives a `document.xml` in which "covers hidden reasoning as well as the answer", "fourteen small, reviewed steps" and "a tight token limit (which covers the model's reasoning as well as its answer), " each sit in one run, and which no longer contains "a shorter answer limit" or "thirteen small". The committed `LLM_Evaluation_Report.docx` passes the same checks, which proves it was rebuilt. Slice 12's `test_a16_word_report_text` still passes. | 13 |
| A13 | Wiki: `Slice-13-Empty-Answers.md` has the three headings and names every `test_a*` method in `tests/test_empty_answers.py` in backticks. `Home.md` contains `\|Slice-13-Empty-Answers]]`. `Slice-4-Experiments.md` and `Slice-9-README.md` each contain "prices now live in config.py; no prices.json is needed" and no longer contain "the cost bar is now 40% and prices live in config.py". `Slice-10-Models.md` contains "Answered in Slice 13". `Slice-12-Cost-Bar.md` contains "Confirmed in Slice 13". | 14 |
| A14 | Lint stand-in: `unused_imports` from `tests.test_rate_limits` finds nothing in `llm_client.py`, `eval_runner.py`, `metrics.py`, `summarize.py`, `ci_gate.py`, `systems.py`, `tests/fakes.py` and `tests/test_empty_answers.py`. Lines stay within 110 characters (`ruff.toml`). ruff `E,F,W` runs in CI. | all |
| A15 | The full suite passes with `python3 -m unittest discover -s tests -t .`: the 205 existing tests plus the new ones, all OK. No existing test is changed. `test_harness.py:252` still sees `{"prompt": 10, "completion": 5}`, and every `tests/test_cost.py` test passes unchanged. | all |

Suggested test names: `test_a1_finish_reason_captured`, `test_a2_row_field_and_log`, `test_a3_cache_compatible`, `test_a4_row_helpers`, `test_a5_summary_section`, `test_a6_warning_and_summary_json`, `test_a7_errors_and_baselines`, `test_a8_no_bar_changes`, `test_a9_ci_gate_warns_only`, `test_a10_ablation_description`, `test_a11_readme_and_layout`, `test_a12_word_report_text`, `test_a13_wiki_and_home`, `test_a14_no_unused_imports`.

## Technical approach
- **`llm_client.py`**: add `finish_reason: str | None = None` after `reasoning_tokens`. In `chat`, take `choice = response.choices[0]` and pass `finish_reason=getattr(choice, "finish_reason", None)`. No other change. `AnswerCache` needs no change.
- **`eval_runner.py`**: after building `tokens`, build the row as today and add `row["finish_reason"] = reply.finish_reason` when it is not `None`. Fixed-answer `ChatResult`s default to `None`. Add the Req 3 `say(...)` line when `actual == ""`.
- **`metrics.py`**: add `is_empty_answer` and `answer_health` next to `row_passed` and `row_slice`. Both are pure functions with no new imports.
- **`summarize.py`**:
  - `system_stats` adds `"answers"`.
  - A helper `empty_warning(stats, ranked_ids) -> str | None` builds the Req 7 line, and both `render` and `summarize` use it.
  - `render` inserts the warning and the new section.
  - `summarize` adds `empty_answers`.
  - `main` writes the warning to `sys.stderr`.
  - No change to cost, criteria or `recommend`.
- **`ci_gate.py`**:
  - Import `answer_health` from `metrics`.
  - `run_gate` adds `report["answers"]`.
  - `render` adds the warning line.
  - `main` prints `::warning::...` before emitting.
  - The `ok` and `failures` logic is untouched.
- **`systems.py`**: replace the `abl-max256` role string only.
- **`tests/fakes.py`**: add the `finish_reason=None` argument. When it is not `None`, resolve it (calling it with `kwargs` if it is callable) and set it on the choice `SimpleNamespace`. The default output is identical to today's.
- **`report/layout.py`**: text edits only (Req 13). Then run `python3 report/build_report.py` and commit the `.docx`.
- Keep the code simple and the writing plain.

## Slices
1. **13 Empty answers and the token limit** ✅ (one PR, branch `slice/13-empty-answers`, built on `slice/12-cost-bar`). Files: `llm_client.py`, `eval_runner.py`, `metrics.py`, `summarize.py`, `ci_gate.py`, `systems.py`, `tests/fakes.py`, `tests/test_empty_answers.py`, `README.md`, `report/layout.py`, `LLM_Evaluation_Report.docx`, `docs/wiki/Slice-13-Empty-Answers.md`, `docs/wiki/Home.md`, `docs/wiki/Slice-4-Experiments.md`, `docs/wiki/Slice-9-README.md`, `docs/wiki/Slice-10-Models.md`, `docs/wiki/Slice-12-Cost-Bar.md`. Suggested order inside the session:
   1. Capture and store `finish_reason` (A1 to A3).
   2. Helpers (A4).
   3. Summary (A5 to A8).
   4. Gate (A9).
   5. The ablation text (A10).
   6. Docs, report and wiki (A11 to A13).
   7. Lint and the full suite (A14, A15).

   Check: A1 to A15 pass.

## Deployment notes
- No new environment variables, secrets, Docker changes or workflow changes. `tests.yml` picks up `tests/test_empty_answers.py` on its own. The `::warning::` line in `ci_gate.py` shows as an annotation in `eval-gate.yml` runs without any workflow edit.
- **Order matters.** Merge this PR, after slice 12, before running the pilot. Do not run `run_experiments.py` on this branch.
- The existing `.cache/answers/` stays valid, because no cache keys change. Answers that come from old cache entries show no `finish_reason`, so "Hit token limit" shows `-` for them. Their empty answers are still counted, because that depends only on the text. To get `finish_reason` for the pilot, it is enough that the pilot's calls are not already cached. No cache clearing is required.
- Rebuilding the report needs a Chromium-based browser. Under WSL, `report/build_report.py` finds Windows Edge. Commit the rebuilt `.docx`.
- After the pilot, read the "Empty and cut-off answers" section before starting the main run (see Open questions 2 and 3).

## Open questions (with defaults)
1. **Keep `abl-max256` or change it?** Default: keep the id and 256, and re-describe it (see "Decision on `abl-max256`"). The alternative, raising the cap, still mixes reasoning and answer, has no principled value, and only shrinks the effect being measured.
2. **Include `abl-max256` in the pilot?** Default: yes, add `--ablations abl-max256` to the pilot command (40 dev items, about 80 extra calls), so the empty rate is known before the main run. If it empties almost every answer (say over 80%), keep it anyway and report it as "a 256-token limit leaves gpt-oss-120b unable to answer". Do not change the value after the main run has started. This is a suggestion for the run instructions, not a check in this slice.
3. **Does `gptoss120b-high` (high effort, 4096 tokens) also empty answers?** Default: leave it at 4096 in this slice. The 2026-12-14 request used 2,046 reasoning tokens on a trivial question at high effort on 20B, so hard items at high effort on 120B may hit 4096. If the pilot shows any empty answers for the ceiling, raise its `max_tokens` (for example to 8192) before the main run, in its own small PR. A ceiling with blank answers is not a ceiling. It is not a pre-committed bar, so changing it before the main run is allowed.
4. **Is `finish_reason` really `"length"` when reasoning uses up the limit?** Default: assume yes, following OpenAI's format. The 2026-12-14 evidence did not record it. If the pilot shows empty answers whose `finish_reason` is `"stop"` or missing, the "Empty" column still counts them, because it depends only on the text. Note the mismatch on the wiki.
5. **Should the CI gate fail on empty answers?** Default: no, it warns (Req 9). Failing would be a new bar that `criteria.py` does not have. Empties already lower the pass rate, so a real regression still fails the gate.
6. **Count empty judge replies?** Default: not in this slice. An empty judge reply is already an unparseable verdict and a fail, and its reason says so. The same-family judge (gpt-oss-120b at low effort, `max_tokens` 1024) is the one at risk. If the agreement study shows unparseable verdicts, a later slice can record judge `finish_reason` the same way.
7. **Should an empty answer be retried?** Default: no. At temperature 0 a retry with the same limit would most likely return the same result, and retrying would hide the very effect the ablation measures.
