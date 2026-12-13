# Slice 5: Judge vs human agreement study (plan Week 3)

Answers "can we trust the automated grader?" with numbers, by comparing judge setups against blind human labels.

## What changed

`agreement.py` has five subcommands. Each one writes into `agreement/`.

1. **`sample runs/<exp> --n 150`** draws a stratified sample from run 0. About a third are judged failures, spread across systems and slices. The judge's verdicts go in `sample_meta.json`, which the labeller never reads.
2. **`label --annotator me`** is a blind pass/fail CLI:
   - It shows the document, question, reference, rubric and answer, but never the judge's verdict.
   - It saves after every label and resumes where you stopped.
   - Each annotator sees the items in a different order.
   - `--overlap 50` gives a second rater 50 shared items, for human-human agreement.
3. **`judge`** re-grades the sample with judge setups:
   - 16 setups in all: {Llama, gpt-oss} × {1-5, binary} × {rubric, none} × {reason first, verdict first}.
   - The default is a core set of 6 that change one thing at a time from the original project's judge (Llama 70B, 1-5 scale, no rubric). The runner's default judge now adds the rubric; `analyze` also scores whichever judge graded the experiment (`original-run-judge`).
4. **`analyze`** reports, for each setup and for the original run's judge:
   - raw agreement and Cohen's kappa
   - the confusion matrix and fail-class precision/recall
   - parse errors and disagreeing ids
   - human-vs-human kappa, which is the ceiling a judge can reach
   - the best setup by kappa.
5. **`bias`** runs three checks:
   - **Self-preference:** the Llama judge's minus the gpt-oss judge's 1-5 score, on Llama and on gpt-oss answers.
   - **Length bias:** pads answers with irrelevant filler and counts verdict flips.
   - **Reference copy:** the reference answer plus a known false claim must fail.

## Acceptance criteria

| # | Criterion | Verified by |
|---|---|---|
| 1 | Sample is ~1/3 failures, covers every system, deterministic per seed | `test_stratified_third_failures_and_spread`, `test_tops_up_when_few_passes` |
| 2 | Labelling never shows judge output; resumable | `test_label_is_blind_and_resumable` |
| 3 | 16 setups defined; core set is a subset; the original project's judge included | `test_setup_matrix` |
| 4 | Kappa, recall on failures and best setup computed correctly | `test_judge_analyze` (perfect judge kappa 1.0; always-pass judge kappa 0, fail recall 0) |
| 5 | Human-human agreement and kappa reported when a second rater exists | `test_judge_analyze` (kappa 2/3 on the test data) |
| 6 | Bias checks detect a padding-sensitive judge, score gaps, and a judge that passes reference-copy probes | `test_bias_checks`, `test_reference_copy_catches_lenient_judge` |

Suite on this branch: 129 tests, OK.

## Manual work this needs

Labelling 150 answers takes you about 2-3 hours. A classmate's 50-item overlap is optional, but it makes the kappa much more convincing.
