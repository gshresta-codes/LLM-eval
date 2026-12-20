# Slice 13: Empty answers and the token limit

On gpt-oss, `max_tokens` covers the model's reasoning and its visible answer together. A long reasoning step can use the whole limit and leave the answer blank, and a blank answer is scored as a fail. Without a count, that drop in pass rate would look like worse answers. This slice makes empty and cut-off answers visible before the pilot run: every result row records why the model stopped, `summarize.py` counts empty answers and answers that hit the limit for every system and warns when there are any, and the CI gate warns too, without failing. The `abl-max256` ablation is kept, and its description now says what it measures on a reasoning model.

## What changed

- **Why the model stopped (`llm_client.py`, `eval_runner.py`).** `ChatResult.finish_reason` is read from `choices[0].finish_reason` (`"stop"`, `"length"` and so on), or `None` when the response has none. A result row gets `finish_reason` only when it is recorded; a missing key means "not recorded", which covers old rows, old cache entries, the fixed answers of the baselines and model errors. Cache keys do not change, and old cache files load with `finish_reason = None`. When the answer text is empty, the run log prints `! Empty answer (finish_reason: ...)`.
- **Row helpers (`metrics.py`).** `is_empty_answer(row)` is True when the model answered but the visible answer is blank after any reasoning was removed; model errors and `actual: None` never count. `answer_health(rows)` returns the number of answered rows, empty rows, rows with a recorded `finish_reason`, rows that hit the token limit (`None` when none were recorded), and empty answers per slice.
- **Summary (`summarize.py`).** Each system gets an `answers` block with those counts and its `max_tokens` (`None` for the baselines). A new section, "Empty and cut-off answers", comes after the cost section (and the sensitivity section, when there is one) and shows max tokens, effort, answers, empty, hit token limit and empty answers by slice, with a fixed note on what the columns mean. When any system has an empty answer, a warning follows the `Split:` header as its own paragraph and is also written to stderr. `summary.json` gains a top-level `empty_answers` block with the total, the systems with empties and the warning. Cost, the criteria and the recommendation are unchanged.
- **CI gate (`ci_gate.py`).** The report gains `answers` for the gate's own run. When there are empty answers, the markdown has a warning as its own paragraph under the verdict and the job prints a `::warning::` annotation. The exit code, `ok` and `failures` do not change: empty answers already count as fails, so a real regression still fails the gate, and the warning tells the reader why.
- **No new bar.** `criteria.py` is unchanged. Empty answers are reported, not judged.
- **Tests (`tests/fakes.py`).** `FakeGroq(replies, usage=None, finish_reason=None)` takes a string or a callable. With the default, the choice has no `finish_reason` attribute, exactly as before.
- **Docs.** The README's ablation line, Results paragraph and limitations say what the token limit covers and that the summary counts empty answers. The Word report says the tight limit covers reasoning too, adds a limitation, and is rebuilt.

**Finding: `max_tokens` includes reasoning.** A Groq request on 2026-12-14 sent gpt-oss-20b a simple question at high effort with `max_tokens` 2048. It returned `completion_tokens` 2048, of which `reasoning_tokens` 2046, and an empty `content`; the reasoning came back in a separate `reasoning` field. So the limit is shared, and the same request confirms slice 12's cost formula: reasoning is inside completion tokens.

**Decision: keep `abl-max256` as it is.** Same id, same 256, on gpt-oss-120b at low effort. Only its description changed: "Max tokens 256, reasoning included: how often a tight cap cuts off or empties the answer, and which slices it hurts". No value of `max_tokens` gives a "short answers only" ablation on gpt-oss, because Groq has no answer-only limit, so any other number measures the same mix of blank and cut-off answers, just less of it. The question it asks is still the useful one for anyone thinking of lowering the limit to save money, and with the new counts its pass-rate drop splits into empty answers, cut-off answers and full answers.

## Acceptance criteria

All in `tests/test_empty_answers.py`, offline. Client and runner tests use `FakeGroq`; summary tests write result files with the helpers from `tests/test_cost.py`.

| # | Criterion | Verified by |
|---|---|---|
| A1 | `finish_reason` is read from the response; an empty reply and a cut-off `<think>` block both give `text == ""`; the default fake gives `None` | `test_a1_finish_reason_captured` |
| A2 | The row has `finish_reason` only when recorded; tokens unchanged; the log prints `! Empty answer (finish_reason: length)` | `test_a2_row_field_and_log` |
| A3 | Cache round-trip keeps `finish_reason`; slice 12 and older cache files load with `None`; `cache_key` unchanged | `test_a3_cache_compatible` |
| A4 | `is_empty_answer` and `answer_health` on blank, whitespace, real, `None` and model-error rows | `test_a4_row_helpers` |
| A5 | The `answers` block and the "Empty and cut-off answers" table for the reference and `abl-max256` (256, 3 empty over 2 runs); `-` when no `finish_reason` was recorded | `test_a5_summary_section` |
| A6 | The warning as the next paragraph after `Split:`, the `empty_answers` block in `summary.json`, and stderr; none of these without empties | `test_a6_warning_and_summary_json` |
| A7 | Model errors are not empty; the floor baseline has none; a shuffled baseline's blank answer counts, with max tokens `-` | `test_a7_errors_and_baselines` |
| A8 | `criteria.py` unchanged (SHA-256); criteria and recommendation are the same whether failing answers are blank or wrong | `test_a8_no_bar_changes` |
| A9 | The CI gate warns (markdown and `::warning::`) but its exit code and failures are the same as for a wrong answer | `test_a9_ci_gate_warns_only` |
| A10 | `abl-max256` keeps its model and 256, with the new description | `test_a10_ablation_description` |
| A11 | README and `report/layout.py` wording | `test_a11_readme_and_layout` |
| A12 | The Word report built from `layout.py` and the committed `.docx` both carry the new text in one run, and not the old wording | `test_a12_word_report_text` |
| A13 | This page names every test; `Home.md` links it; wiki wording fixes for slices 4, 9, 10 and 12 | `test_a13_wiki_and_home` |
| A14 | No unused imports in changed files and no new lines over 110 characters (ruff `E,F,W` runs in CI) | `test_a14_no_unused_imports` |
| A15 | Full suite passes, no existing test changed | `python3 -m unittest discover -s tests -t .` |

## Open points

- **Is `finish_reason` really `"length"` when reasoning uses up the limit?** Assumed yes, following OpenAI's format; the 2026-12-14 request did not record it. If the pilot shows empty answers with `"stop"` or no `finish_reason`, the "Empty" column still counts them, because it depends only on the text. Note the mismatch here if it happens.
- **Include `abl-max256` in the pilot** (`--ablations abl-max256`, about 80 extra calls) so the empty rate is known before the main run. If it empties almost every answer, keep it and report that a 256-token limit leaves gpt-oss-120b unable to answer. Do not change the value once the main run has started.
- **The ceiling (`gptoss120b-high`, 4096 tokens) may also empty answers** on hard items. If the pilot shows any, raise its `max_tokens` (for example to 8192) in its own small PR before the main run.
- **Empty judge replies are not counted.** An empty judge reply is already an unparseable verdict and a fail. If the agreement study shows unparseable verdicts, a later slice can record the judge's `finish_reason` the same way.
- **Empty answers are not retried.** At temperature 0 a retry with the same limit would most likely return the same result, and it would hide the effect the ablation measures.
- **Answers from old cache entries show no `finish_reason`,** so "Hit token limit" shows `-` for them. Their empty answers are still counted.
