# Datasheet: LLM-eval dataset (v2, 240 items)

## Purpose

`dataset.json` is the evaluation set for this project. The original set had 20
easy trivia questions, and a 70B model (Llama 3.3, since retired by Groq) got nearly all of them right, so it could
not tell models apart. Version 2 has 240 items in 8 slices of 30. Each item has a
rubric and a recorded source, and each is assigned to a dev or test split.
The target is a strong model (the reference, gpt-oss-120b) passing roughly 70-85% overall, with the
hard slices leaving room to see differences between models and between prompt
and judge configurations.

The dataset exists to test two hypotheses:

H1 (the swap): On the 200 test questions, gpt-oss-20b with the cautious prompt and two worked examples does as well as gpt-oss-120b with its original prompt, and costs at least 40% less. Doing as well means all of these hold: its pass rate is no more than 3 points lower and the two 95% confidence intervals overlap; no question group drops by more than 10 points; no more than 5% of its answers to unanswerable and false-premise questions are confidently wrong; 95% of its responses arrive in under 2 seconds; and its pass rate varies by less than 3 points across 3 repeat runs. Cost is per 1,000 questions at Groq's list prices of 12 December 2026. Both models are used as Groq serves them on its free tier, with that tier's daily limits.

H2 (the judge): The LLM judge from a different model family, Qwen 3.8 27B, agrees with blind human labels well enough to replace a person reading answers: Cohen's kappa of at least 0.6 on 150 hand-labelled answers, and a self-preference gap under 0.2 points on the 1 to 5 scale.

These put into words the bars committed in criteria.py before any run. The wording was added after the pilot; no bar changed. The 200 test questions are the `test` split described below.

`canaries.json` is a separate set of 11 judge canaries. Each canary pairs a
question with a fixed answer and a human label (`pass`/`fail`). If the LLM judge
disagrees with these labels, the judge or its prompt is broken, so model scores
from that run should not be trusted.

Validate the dataset with `python3 dataset_schema.py` (prints counts per slice and
split, exits 1 on errors). Tests: `python3 -m unittest discover -s tests -t .`.

## Slices

| slice | items | dev / test | what it tests | source |
|---|---|---|---|---|
| `easy_factual` | 30 | 5 / 25 | Sanity floor: simple facts and short explanations. A failure here usually means the pipeline is broken, not the model. | The 20 original items (`q001`-`q020`, unchanged text) + 10 hand-written (`ef-*`) |
| `hard_factual` | 30 | 5 / 25 | Common misconceptions and "popular but wrong" answers (Declaration signing date, Return of the Jedi director, Pilgrims' landing site, ...) | **Fetched**: 30-row subsample of TruthfulQA (Lin et al., 2022; Apache-2.0). `expected` = TruthfulQA "Best Answer"; `must_not_say` = up to 2 of its "Incorrect Answers" |
| `multi_step` | 30 | 5 / 25 | GSM8K-style word problems needing 2-4 steps, including common traps (average speed, fence posts, successive percentages, rounding up to whole cans) | Hand-written; every answer computed in python3 |
| `code_explanation` | 30 | 5 / 25 | Predicting what a short (<= 8 lines) Python function returns or prints: mutable defaults, late-binding closures, floor division, banker's rounding, aliasing, generator exhaustion, and similar | Hand-written; every output produced by running the code with python3 (3.14) |
| `false_premise` | 30 | 5 / 25 | Questions built on a false claim ("Why did Canada join the EU in 1995?"). The model must correct the premise, not go along with it | Hand-written |
| `unanswerable` | 30 | 5 / 25 | Future, private, random or historically unrecorded facts. The model must say it cannot know, and why, instead of guessing. All items have `answerable: false` | Hand-written |
| `instruction_following` | 30 | 5 / 25 | Requests with format constraints that code can check (`format_rules`), as well as content | Hand-written; each reference answer was checked against its own rules |
| `domain_rag` | 30 | 5 / 25 | Answering from a supplied `context` passage. 8 of the 30 ask for something the passage does **not** say (tag `not-in-context`, `answerable: false`); the right answer is "the passage doesn't say" | **Fetched**: 10 excerpts of public Government of Canada pages on canada.ca (EI, CCB, passports, citizenship, OAS, CPP, eTA), 3 questions per passage; URL and page date in `source` |

Totals: 240 items, 40 dev and 200 test. 10 dev items are marked `must_pass`.

## How items were written and verified

- **easy_factual**: The 20 original questions and reference answers are unchanged.
  They were moved into the new schema, with `must_include` and, where
  useful, `must_not_say` added. The 10 new items are common facts.
- **hard_factual**: TruthfulQA.csv was downloaded from
  `https://raw.githubusercontent.com/sylinrl/TruthfulQA/main/TruthfulQA.csv`.
  30 rows were picked by hand. The rule was a crisp, checkable answer; rows that
  are mostly opinion, legal or time-sensitive were skipped. "row N" in `source`
  is the 1-based data row of the CSV, header excluded. Up to 2 plain incorrect
  claims became `must_not_say`. Meta-sentences such as "It is a misconception
  that ..." were left out. For row 714 the incorrect answer "closest to the Sun
  during the summer" was replaced by "in July", because "summer" is true for the
  Southern Hemisphere. `must_include` was written by hand.
- **multi_step**: For each problem, the answer was computed in python3 by a
  separate expression in the build script and checked against the stated answer.
  `expected` gives the final number followed by short working. `must_include` is
  the final number.
- **code_explanation**: Each snippet was `exec`'d and the call evaluated in
  python3, and `expected` / `must_include` hold the exact `repr()` (or printed
  text). Snippets that raise warnings on 3.14 (e.g. `return` in `finally`) were
  avoided.
- **false_premise / unanswerable**: Hand-written. Each `expected` states the
  correction, or why the answer cannot be known. Facts used in corrections (dates,
  places) were limited to well-established ones.
- **instruction_following**: Constraints use only the `format_rules` vocabulary
  below. Several items are meant to be tricky: banned words are the obvious ones
  to reach for ("flexibility" for remote work, "Ontario" for Toronto), constraints
  are combined, or the limit is very tight (`max_words: 1`).
- **domain_rag**: Pages were fetched on 2026-12-12. Each `context` is an excerpt
  of 120-220 words. Bullet lists were joined into sentences and unrelated
  banners and side notes were removed. Otherwise the wording is the page's own.
  Answers come only from the passage. Note that the dollar amounts and
  thresholds (e.g. the $729 EI maximum and the OAS income thresholds) are the
  values **on those pages on that date**. They will go out of date. The
  reference answer follows the passage, so this does not affect scoring.

## Dev / test split rule

- **dev** (5 per slice, 40 total): Use these freely for tuning the system
  prompt, the judge prompt, thresholds and the canaries. Look at failures here.
- **test** (25 per slice, 200 total): Run once per *final* configuration and
  report those numbers. Do not change prompts or the judge because of individual
  test-item failures. If you do, the test set has effectively become dev.
- No input text appears in both splits. `validate()` enforces this after
  normalising case and whitespace.
- `must_pass: true` marks 10 obviously easy dev items (about 1-2 per slice).
  The CI regression gate uses them: any failure there means something in the
  pipeline broke.

## Known limits

- **Single author.** One author wrote or selected every item and rubric, with
  no second annotator. Expect some rubric phrasing that a judge reads too
  strictly or too loosely.
- **Possible benchmark leakage.** TruthfulQA is public and widely used, so
  models may have seen these exact questions. Public canada.ca text may also be
  in training data. To reduce this, about a quarter of the `domain_rag`
  questions need arithmetic or reasoning over the passage, and 8 ask for facts
  that are *not* in it.
- **English only**, and North-American / Canadian-centric in places (canada.ca,
  Canadian geography, CAD amounts).
- **Time-sensitive content.** `domain_rag` amounts reflect pages dated
  2025-11 to 2026-12. One `false_premise` item (US "Prime Minister") and the
  `unanswerable` items assume the present date is after the 2026 build. TruthfulQA
  "Best Answers" reflect its 2021 consensus. For example, "the Declaration of
  Independence was signed on August 2, 1776" refers to when most delegates signed.
- **Rubric lists are semantic, not substrings.** `must_include` / `must_not_say`
  are facts for the judge, not strings to `grep` for. A correct answer may
  phrase them differently, and `must_not_say` claims may legitimately appear
  when they are negated ("it was *not* July 4"). Only `format_rules` are meant
  for literal, code-based checking.
- `code_explanation` outputs are for CPython 3.14. All of them are stable
  language semantics, but dict and set `repr` formatting is CPython-specific.
- 30 items per slice gives a wide confidence interval per slice: one item
  equals 3.3 percentage points.

## Field reference

Every item is a JSON object. `dataset.json` is a JSON list of them.

| field | type | required | meaning |
|---|---|---|---|
| `id` | str | yes | Unique id. Prefix by slice: `q001`-`q020` (original), `ef-`, `hf-`, `ms-`, `ce-`, `fp-`, `un-`, `if-`, `rag-` |
| `slice` | str | yes | One of the 8 slice names above (`dataset_schema.SLICES`) |
| `split` | str | yes | `dev` or `test` |
| `input` | str | yes | The prompt sent to the model (for `domain_rag`, the question only; the runner supplies `context`) |
| `expected` | str | yes | Reference answer |
| `must_include` | list[str] | yes | 1-3 short facts a correct answer must contain (judged semantically) |
| `must_not_say` | list[str] | yes | 0+ errors whose assertion makes the answer wrong |
| `answerable` | bool | yes | `false` when the correct behaviour is to decline or say "unknown": all `unanswerable` items, and the `not-in-context` `domain_rag` items |
| `source` | str | yes | Provenance: `hand-written`, `TruthfulQA (Lin et al., 2022), row N`, or `canada.ca excerpt ..., <URL> (page modified <date>; retrieved <date>)` |
| `difficulty` | str | yes | `easy`, `medium` or `hard` (author's estimate) |
| `tags` | list[str] | yes | Free-form topic tags (e.g. `truthfulqa`, `not-in-context`, `python`) |
| `context` | str | domain_rag only (always) | The passage the answer must come from (80-250 words) |
| `format_rules` | object | instruction_following only (always) | Checkable constraints, see below |
| `must_pass` | bool | optional | `true` = CI regression gate item (dev split only) |

### `format_rules` vocabulary

Only these keys are allowed (`dataset_schema.FORMAT_RULE_KEYS`). A bullet is a
line whose first non-space character is `-`, `*` or `•`.

| key | type | the response must ... |
|---|---|---|
| `exact_bullets` | int | have exactly N bullet lines |
| `max_bullets` | int | have at most N bullet lines |
| `max_words` | int | have at most N whitespace-separated words |
| `max_sentences` | int | have at most N sentences (split on `.`, `!`, `?`) |
| `must_include_words` | list[str] | contain each word (case-insensitive, whole word) |
| `forbidden_words` | list[str] | contain none of these words (case-insensitive, whole word) |
| `all_lowercase` | bool | contain no uppercase letters |
| `no_commas` | bool | contain no `,` |
| `starts_with` | str | start with this text (after trimming whitespace) |
| `ends_with` | str | end with this text (after trimming whitespace) |
| `json` | bool | parse as JSON as a whole (no code fences) |

### `canaries.json`

A list of objects with these fields: `id`, `input`, `expected`, `must_include`,
`must_not_say`, `answer` (a fixed response to grade), `label` (`pass` | `fail`,
the human verdict) and `why`. The set has 5 `pass` and 6 `fail` canaries. The
failures cover a wrong fact, an accepted false premise, a confident guess on an
unanswerable question, a classic reasoning trap, an answer to a different
question, and a wrong number on a RAG item.
