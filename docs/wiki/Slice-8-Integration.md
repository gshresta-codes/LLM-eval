# Slice 8: Dataset and scorer integration

The dataset (Slice 2) and the scorers (Slices 1 and 3) were built in parallel. This slice makes them agree, and fixes the shuffled baseline for items where "I don't know" is the right answer.

## What changed

- **`exact_match` reads the dataset the way the datasheet defines it.**
  - Items to be declined (`answerable: false`) pass when the answer declines (`checks.detect_refusal`).
  - Items with `format_rules` pass when every rule holds (`checks.check_format`).
  - Other items pass when every `must_include` fact appears, either verbatim or with at least 60% of its content words present. Hedging words such as "about" and "around" are ignored.
  - `must_not_say` is no longer matched literally. It is judged by meaning, and the literal check failed correct answers (for example, "250 x 1.2" tripped the "$250" rule).
  - Reference answers now pass `exact_match` 224 of 240 times, up from 161. One known exception: `un-020` ("What is the largest prime number?") is in the unanswerable slice, but its right answer explains that no largest prime exists rather than declining, so the refusal check fails it. The judge grades it by meaning.
  - Side effect worth knowing: the "I don't know" floor now passes 42 of 240 items under `exact_match` (30 unanswerable, 8 not-in-context RAG questions and 4 format items a short refusal happens to satisfy).
- **Shuffled baseline.** Unanswerable items only get answers written for answerable questions. Before, refusals were swapped between unanswerable items and still counted as correct. The CI canary already excluded them (Slice 6); the experiment baseline now does the same.

## Acceptance criteria

| # | Criterion | Verified by |
|---|---|---|
| 1 | Declined items need a refusal | `test_unanswerable_needs_refusal` |
| 2 | Format items are scored on their rules | `test_format_rules` |
| 3 | Denying a `must_not_say` claim is not a fail | `test_must_not_say_left_to_judge` |
| 4 | At least 85% of reference answers pass `exact_match` | `test_dataset_references_mostly_pass` (measured: 93%) |
| 5 | Shuffled baseline never gives a declined item another declined item's refusal | `test_shuffled_keeps_refusals_off_declined_items` |
| 6 | The full pipeline runs end to end on the real dataset with a fake model | Manual smoke run: experiment, summary, agreement sample and error export |

Suite on this branch: 146 tests, OK.
