# Slice 2: A larger, sliced dataset (plan Week 2)

Grows the dataset from 20 trivia questions (all of which passed) to 240 items in 8 slices of 30, so that models can fail and the differences between them show. At 240 items the 95% CI on a pass rate is about ±6 points, against ±17 at 20.

## What changed

- **`dataset.json`**: 240 items. Each has an `id`, `slice`, `split`, `input`, `expected` (reference answer), `must_include` (1-3 facts a correct answer must convey), `must_not_say` (known wrong claims), `answerable`, `source`, `difficulty` and `tags`. Optional fields: `context` (domain_rag), `format_rules` (instruction_following) and `must_pass` (the CI gate).
- **Slices**:

  | Slice | Source |
  | --- | --- |
  | easy_factual | The original 20 items (text unchanged) plus 10 hand-written |
  | hard_factual | 30 rows of TruthfulQA (Lin et al., 2022), fetched |
  | multi_step | Hand-written; every answer computed in Python |
  | code_explanation | Hand-written; every output produced by running the code |
  | false_premise | Hand-written |
  | unanswerable | Hand-written |
  | instruction_following | Hand-written; constraints written as checkable `format_rules` |
  | domain_rag | Excerpts from 10 canada.ca pages, fetched 2026-12-12; 8 questions ask for something the passage doesn't say |

- **Split**: 5 dev and 25 test items per slice (40 dev, 200 test). Dev is for tuning prompts and the judge. Test is run once per final configuration. 10 dev items are marked `must_pass`.
- **`dataset_schema.py`**: `validate(items)` and `summary(items)`, plus a CLI that exits 1 on errors. It checks unique ids, required fields and types, allowed values, that `context` and `format_rules` appear only on the right slices, and that no question is in both dev and test. The CLI prints counts per slice and split; the unit tests enforce 30 per slice with 5 dev and 25 test.
- **`canaries.json`**: 11 fixed answers with human labels (5 pass, 6 fail). The CI gate uses them to check that the judge still works.
- **`DATASET.md`**: datasheet covering purpose, slices, how items were written and checked, the split rule, known limits and a field reference.

## How to read the rubric

`must_include` and `must_not_say` are facts for the judge to assess by meaning, not strings to match. A correct answer may quote a `must_not_say` claim in order to deny it. Only `format_rules` are checked literally.

## Acceptance criteria

| # | Criterion | Verified by |
|---|---|---|
| 1 | 240 items, 30 per slice, 5 dev / 25 test each | `test_counts_per_slice_and_split` (the CLI prints the counts) |
| 2 | Every item passes schema validation | `validate(dataset) == []` |
| 3 | The validator catches each kind of error | Bad-input tests in `tests/test_dataset.py` |
| 4 | No question appears in both dev and test | Validator overlap check |
| 5 | Canaries are well formed and include both labels | `tests/test_dataset.py` |
| 6 | Each item records its source; fetched items cite where they came from | `source` field, datasheet |

Suite on this branch: 54 tests, OK.

## Known limits

- One author.
- TruthfulQA items may be in the models' training data.
- English only.
- canada.ca dollar amounts will go out of date.
- A few answers depend on the date (for example the "Prime Minister of the United States" false-premise item).
