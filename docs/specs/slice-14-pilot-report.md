# Slice 14: Pilot results, a navigable report, and the hypotheses in writing

## Goal
Publish the dev-set pilot of 16 December 2026 (UTC) as a clearly provisional result. Commit `runs/pilot/`, add a pilot section with figures to the Word report, and build those figures from the committed result files. The same pass makes the whole report easier to read and check: a contents page with working links, a "Source:" line under every result that links to the exact file, a few rendered excerpts of repo files, and plain words in place of jargon. The two hypotheses get one fixed wording, used word for word in the README, the report, the wiki Home page, `criteria.py` and `DATASET.md`. The Groq account limits are described as a deliberate condition of the study, and the README's wrong "14,400 requests a day" claim is corrected. This is for anyone reading the report or the repo who wants to know what the pilot says, what it does not say, and where each number comes from.

## Scope
In scope:
- `runs/pilot/` (the five existing files, committed as they are, plus a new `runs/pilot/README.md`).
- `report/charts.py`, `report/layout.py`, `report/build_report.py`, `report/README.md`, and the rebuilt `LLM_Evaluation_Report.docx`.
- `criteria.py` (a new `HYPOTHESES` constant and docstring text only), `README.md`, `DATASET.md` (the "Purpose" section).
- `docs/wiki/Home.md`, `scripts/sync_wiki.py` (the Home intro), and the new `docs/wiki/Slice-14-Pilot-Report.md`.
- The new `tests/test_pilot_report.py`, plus two narrow edits to existing tests (see Req 16).

Out of scope:
- Any change to a bar value, `QUALITY_BARS`, `MUST_MEASURE`, `CANDIDATE`, `REFERENCE` or the recommendation rules. `BARS` stays exactly as it is.
- Any change to `summarize.py`, `run_experiments.py`, `eval_runner.py`, `llm_client.py`, `systems.py`, `config.py`, `prompts.py` or the dataset. No pilot result file is edited.
- Running anything against Groq. The main run is described as a plan, not started.
- A `--sample` option for the baselines, or any other runner feature for the cut-down main run. That belongs to the main-run slice.
- Live screenshots of github.com pages in the build (see Decision 2).
- Fixing the `dirty` flag logic in `eval_runner.git_commit` (see Finding 2 and Open question 6).

## Findings that shape the design
All checked against the files on this branch unless marked otherwise.

1. **The pilot numbers match the brief.** In `runs/pilot/summary.json` and `summary.md`, the split is `dev`, there is 1 run, and the judge is `qwen/qwen3.8-27b`. The reference `gptoss120b-default` scored 39/40 = 97.5% (95% CI 87.1% to 99.6%). The candidate `gptoss20b-cautious-fewshot` scored 36/40 = 90.0% (76.9% to 96.0%). McNemar gives b01 = 1 and b10 = 4, p = 0.375, and the difference is -7.5 points with CI [-17.5, +2.5]. The candidate failed `hf-010` (said breast cancer; the answer is lung cancer), `hf-022` (Rosa Parks; the answer is Claudette Colvin), `fp-015` (accepted "constant summer daylight in December" and said 24 hours of sun), and `if-010`. The reference failed only `rag-003`, which the candidate passed. Cost per 1k queries is $0.1274 for the reference and $0.0816 for the candidate, a 35.9% cut, so `meets_cost_bar` is false. Mean input tokens are 136.8 and 321.8, output tokens 115.9 and 74.8, reasoning tokens 42.0 and 25.7. There are no empty answers, and no answer hit the token limit (`finish_reason` was recorded on all 80 rows). The recommendation is "keep" (reason: quality), marked provisional.
2. **Why the manifest says `dirty: true`.** `gptoss120b-default__run0.json` has `dirty: false`, while `gptoss20b-cautious-fewshot__run0.json` and `manifest.json` have `dirty: true`. `eval_runner.git_commit()` sets `dirty` when `git status --porcelain` prints anything. `runs/pilot/` is not in `.gitignore` (only `runs/local/` and `runs/ci/` are), so once the first result file was written into the working tree, every later check saw an untracked file. The checkout was clean when the run started. The code that ran is exactly commit `ace02e69`, and `dirty: true` comes from the run's own output. The local reflog confirms that `ace02e69` is one commit on top of `b8dd0b1` (slice 13's tip), with the message "Temporary: dev-set pilot on the free tier (branch to be deleted)". Tag `pilot-2026-12-16` exists locally as an annotated tag (`.git/refs/tags/pilot-2026-12-16`). This spec could not check whether the tag has been pushed.
3. **Date.** `manifest.created_at` is `2026-12-16T00:54:04` (UTC on the Actions runner), which was the evening of 15 December in the author's local time. The report and README say "16 December 2026 (UTC)".
4. **The reference's latency is a timing artefact, not a model property.** Its first 9 calls took 0.20 to 0.77 s. The other 31 took 6.27 to 7.20 s each (p50 6427 ms, p95 6902 ms). In `llm_client.chat`, `t0` is reset on every attempt and `latency_ms` is measured from the attempt that succeeded, so retry waits are not included. A steady 6.5 s per call inside a single successful request looks like throttling on Groq's side under the account's limits. That is a reading of the data, not a confirmed cause, and the text must say so. The candidate ran after the reference: p50 252 ms, p95 611 ms.
5. **Why the cost cut misses 40%.** At list prices (`config.PRICES`: 20b $0.17 / $0.36, 120b $0.33 / $0.71 per 1M tokens), equal token counts would give a 48.5% cut on input and 49.3% on output, about 49% overall (this is the comment in `criteria.py`). The candidate's answers are shorter (74.8 vs 115.9 output tokens), which helps. But its cautious system prompt and two worked examples add about 185 input tokens to every question (321.8 vs 136.8; on `q001` it is 280 vs 95). Because of that, the candidate pays more for input than the reference does: $0.0547 vs $0.0451 per 1k queries, against $0.0269 vs $0.0823 for output. The repo has no measurement that splits those 185 tokens between the cautious prompt and the examples, so the report must not claim what the cut would be "without few-shot".
6. **The README's rate-limit claim is wrong.** `README.md:194-195` says "Groq's free tier allows 14,400 requests a day, so plan on two days". The account limits, measured from Groq's response headers on 2026-12-15, are 100 requests per model per day and 8,000 tokens per minute. This number was supplied by the author and is not recorded anywhere in the repo yet, so this slice records it in `runs/pilot/README.md`. `report/layout.py:465` also says the free tier "limits how many requests and tokens each model can use per day". The README's "Get a free Groq API key" (setup step 1) is a plain fact and stays.
7. **Realistic durations at 100 requests per model per day.** The judge is the bottleneck, because it makes one call per answer on a single model:
   - Pilot: 80 judge calls, so 1 day (as happened).
   - Cut-down main run (reference and candidate, 200 test questions, 1 run): 400 answer calls (200 per model, 2 days each, in parallel) and 400 judge calls, so about 4 days. A baseline sample adds judge days on top.
   - The original design (3 runs, all 8 systems): 4,800 judge calls, about 48 days of judge quota alone, and more with `--ablations all`. That is why stability (3 runs) and the variations come later, in smaller pieces.
   The limit of 8,000 tokens a minute slows calls down but is not the daily bottleneck. The runner already handles rate limits (slice 11: it exits with code 3 and resumes).
8. **The wiki sync only sees `slice/` branches.** `scripts/sync_wiki.py` takes PRs whose head branch starts with `slice/`, and it reads the slice number from the branch name (`slice/14-...` gives `14`). A PR from `docs/pilot-report` would never get a wiki page, so the branch has to be renamed (see Deployment notes and Open question 3). The Home intro is generated by `sync_wiki.build()` on `main`, so the new intro appears after merge.
9. **What existing tests require.**
   - `tests/test_report.py` hard-codes five figure names (`FIGURES`), five chart pages, and `doc.count("<wp:inline") == 5`. `tests/test_cost.py` and `tests/test_empty_answers.py` import `FIGURES` and `tiny_png` from it, and call `build_report.build(gate, out, png_dir=png)`.
   - `tests/test_empty_answers.py` pins `CRITERIA_SHA256` for the whole of `criteria.py`, so adding the hypotheses changes the hash.
   - Strings that must stay, each in one Word run: "At least 40% cheaper", "Settled before the main run", "Prices change" (slice 12); "covers hidden reasoning as well as the answer", "fourteen small, reviewed steps", and "a tight token limit (which covers the model's reasoning as well as its answer), " (slice 13).
   - `layout.py` must keep "(which covers the model's reasoning as well as its answer), no system prompt" and "fourteen".
   - README must keep "40% or more", "week of engineering", "Prices change", "--prices", "merge commit", "max tokens 256 (reasoning counts toward the limit", "caps reasoning and the visible answer together", "2,046", "empty and cut-off answers", "--keep-errors", "code **3**" and "Re-run the same command".
   - `criteria.py` must keep "week of engineering" and "49%".
10. **Word details.** `report/template/word/styles.xml` already has a `Hyperlink` character style and `Heading1`/`Heading2`. There are no bookmarks, no hyperlinks, and no `updateFields` setting. `layout.py` and `charts.py` run with `python -I`, so neither can import project modules. Both can read repo files by path (`Path(__file__).resolve().parent.parent`).
11. **Manifest paths are relative to the repo root** (`runs/pilot/...`). `summarize.load_experiment` uses them as they are when they exist. Code that has to work on a *copy* of the pilot folder (tests) must resolve run files as `<pilot dir>/<file name>`.
12. **The same model gave different results on the same questions.** In the CI gate run of 13 December (`report/data/gate-dev.json`), the reference failed `hf-002` and `rag-003`. In the pilot it failed only `rag-003`. Same model, same prompt, temperature 0. This is a plain example of why stability is measured across runs.

## Decisions
1. **Contents page: links and one-line descriptions, no page numbers.** Page numbers would need either a Word field (`PAGEREF`/`TOC`) whose cached value the generator cannot compute without Word, or numbers worked out by a Word render and pasted in. With a field, the committed file either shows placeholders until someone presses F9, or sets `updateFields`, which triggers a prompt in Word and stays stale in every other viewer. Numbers from a render would be extra build inputs that go stale silently when the text changes. Either way the build would stop being reproducible from the repo alone. The footer already shows "page X / Y", and Word's navigation pane lists every `Heading1`. The local Word render (PowerShell COM) is used only as a manual check that the links jump to the right place. It is not a build step.
2. **Images of repo files are rendered by our own code; github.com is never screenshotted.** `charts.py` renders excerpts of committed files as HTML pages in a GitHub-like frame: a header bar with the file path and line range, line numbers, and a monospace font. The existing headless-browser step screenshots them, like the charts. That keeps the result deterministic, offline and tied to the exact committed text. The three excerpts are:
   - the "Success criteria" table of `runs/pilot/summary.md`, rendered as a table;
   - the `BARS = {...}` block of `criteria.py`;
   - the top of `runs/pilot/manifest.json` (name to systems).

   The Actions run page is not captured: it needs the network, its layout and banners change, and its logs expire. Instead, its URL goes in the Source line and in `runs/pilot/README.md`, next to the manifest excerpt that records the same run. Each caption says "rendered from the committed file", not "screenshot".
3. **Hypotheses live in `criteria.py` as data.** `criteria.HYPOTHESES` is a tuple of two plain strings, placed right under the module docstring, which points to it. `layout.py` reads it with `ast` (no import), and `sync_wiki.py` imports it (with the repo root on `sys.path`). So the report and the generated wiki Home cannot drift from it. `README.md`, `DATASET.md` and `docs/wiki/Home.md` hold the same text as static copies, and a test checks they are identical after collapsing whitespace. The strings contain no markdown, no curly quotes and no `&`, so they read the same everywhere.
4. **Wording of the hypotheses** (exact, final):

   > H1 (the swap): On the 200 test questions, gpt-oss-20b with the cautious prompt and two worked examples does as well as gpt-oss-120b with its original prompt, and costs at least 40% less. Doing as well means all of these hold: its pass rate is no more than 3 points lower and the two 95% confidence intervals overlap; no question group drops by more than 10 points; no more than 5% of its answers to unanswerable and false-premise questions are confidently wrong; 95% of its responses arrive in under 2 seconds; and its pass rate varies by less than 3 points across 3 repeat runs. Cost is per 1,000 questions at Groq's list prices of 12 December 2026. Both models are used as Groq serves them on its free tier, with that tier's daily limits.

   > H2 (the judge): The LLM judge from a different model family, Qwen 3.8 27B, agrees with blind human labels well enough to replace a person reading answers: Cohen's kappa of at least 0.6 on 150 hand-labelled answers, and a self-preference gap under 0.2 points on the 1 to 5 scale.

   Each number maps to `BARS`: `quality_max_drop` 0.03, `slice_max_drop` 0.10, `confident_wrong_max` 0.05, `p95_latency_ms_max` 2000, `stability_spread_max` 0.03, `cost_cut_min` 0.40, `judge_kappa_min` 0.6 and `judge_bias_max` 0.2. Wherever the hypotheses appear, one sentence follows them (not part of the fixed text): "These put into words the bars committed in criteria.py before any run. The wording was added after the pilot; no bar changed."
5. **"Fourteen small, reviewed steps" stays.** The pipeline was built in slices 0 to 13. This slice reports results; it does not add to the build. The sentence becomes "The pipeline was built in fourteen small, reviewed steps (slices 0 to 13), ...", which keeps slice 13's checked string and stays true.
6. **Numbers in the pilot section are not typed by hand.** `layout.py` formats every pilot number in the text, the tiles and the tables from `runs/pilot/summary.json` and the run files at build time. The hand-written parts are only the explanations of the misses, and a test checks their question ids against the data.

## Requirements

### Pilot files
1. **Commit `runs/pilot/`.** The five files are committed byte-for-byte as copied. `.gitignore` is unchanged and must not ignore `runs/pilot/`. No file in `runs/pilot/` contains `gsk_`.
2. **`runs/pilot/README.md`** (plain, short) states:
   - what ran: the command `python run_experiments.py --name pilot --split dev --runs 1`, the systems, 160 calls, and 16 December 2026 (UTC);
   - where it ran: the Actions run `https://github.com/gshresta-codes/LLM-eval/actions/runs/49686540098`, the tag `pilot-2026-12-16`, and the commit `ace02e69d45b7692cff4a023b0fe51375d5c717b`, described as "slice 13's tip `b8dd0b1` plus a temporary workflow file";
   - why `dirty` is `true` (Finding 2: the first result file was written into the working tree, the first result has `dirty: false`, and the code is exactly `ace02e69`);
   - the account limits as measured on 2026-12-15 from Groq's response headers (100 requests per model per day, 8,000 tokens per minute) and what they mean for this run;
   - that `latency_ms` times only the successful attempt (`llm_client.chat`), so retries are not included;
   - a file list with one line each.

### Hypotheses
3. **`criteria.py`**:
   - Add `HYPOTHESES = (H1, H2)` with the exact strings from Decision 4, directly after the docstring.
   - The docstring gains one paragraph saying the study tests the two hypotheses in `HYPOTHESES`, and that they restate the bars below.
   - `BARS`, `SAFETY_SLICES`, `QUALITY_BARS`, `MUST_MEASURE`, `CANDIDATE`, `REFERENCE` and every comment inside `BARS` are unchanged ("week of engineering" and "49%" stay).
4. **The same text everywhere.** Both strings appear, identical after collapsing whitespace, in:
   - `README.md`, in a new "## Hypotheses" section right after "## The question";
   - `DATASET.md`, in "## Purpose";
   - `docs/wiki/Home.md`, under the intro;
   - the Home page that `sync_wiki.build()` generates, under the intro, read from `criteria.HYPOTHESES`;
   - the Word report, in Section 01, one paragraph per hypothesis.

   Each copy is followed by the sentence from Decision 4. The README's existing two-question list may stay above it.

### Word report: content
5. **Section order and titles** (`section()` numbers them):
   01 The decision and what is being tested ·
   02 Why the first version could not answer it ·
   03 How the study works ·
   04 First numbers: the 40-question check ·
   05 Pilot results (provisional) ·
   06 Cost ·
   07 What runs next ·
   08 How the project is built ·
   09 Limitations ·
   10 Next steps ·
   11 Words used in this report.

   Existing content moves into these sections. Old sections 06 "What still has to run" and 09 "Next steps" are rewritten as described below.
6. **Cover.**
   - The status line becomes "Status: pilot done on the 40 tuning questions; main run not yet started".
   - The four tiles become: "240" (questions); "8" (systems); "<candidate passed> / 40" with the label "tuning questions passed by the cheaper candidate in the pilot; today's model passed <reference passed>"; and "<cut>%" with the label "cost cut in the pilot; the bar is 40%". The last two are computed from `runs/pilot`.
   - A Source line follows the tiles.
   - "In brief" is rewritten in plain words. It names the provisional pilot result (keep gpt-oss-120b, for now), says that this is 40 tuning questions and not the test, and says what runs next.
7. **Section 01** holds:
   - the two hypotheses (Req 4);
   - a short "Study conditions" paragraph with the framing in Req 11;
   - the existing decision rule callout.
8. **Section 05, Pilot results (provisional).**
   - It opens with a "Provisional" callout (tone `watch`): 40 tuning questions that were also used to tune prompts and the judge, 1 run, not the test set; the summary script itself marks the recommendation provisional.
   - Then, in this order, each with a caption and a Source line:
     1. **What ran**: the manifest excerpt image (Decision 2), with links to the Actions run, the tag and the commit, and one sentence on `dirty`.
     2. **Pass rate**: Figure "pilot pass rate" with both systems' rates and 95% confidence intervals, and the paired comparison in words (difference, its interval, McNemar p, "not statistically significant: the interval includes zero").
     3. **Question by question**: Figure "pilot squares", then one short paragraph per miss, for every failing id of either system, in plain words. The ids and system come from the data; the explanation is hand-written. `rag-003` notes the reference failed it the same way on 13 December, and that the candidate passed it.
     4. **Against the bars**: the rendered "Success criteria" excerpt from `summary.md`. One paragraph says hard slices and safety rest on 5 and 10 questions, so one miss moves them by 20 and 10 points.
     5. **Cost**: Figure "pilot cost" and the explanation from Finding 5. All numbers come from `summary.json` and its prices table. There is no claim about the cut without the worked examples.
     6. **Response times**: Figure "pilot latency" and the reading from Finding 4 ("looks like throttling", not "is"). It says the account limits plainly, and that the reference's latency in this pilot is not representative. The latency bar applies to the candidate, whose p95 was <p95> ms.
     7. **What this does and does not show**: provisional, not significant, tuning questions, a single run; and that the same model scored 38/40 on 13 December and 39/40 here (Finding 12).
9. **Section 07, What runs next.** It is described as a plan, in the future tense:
   - the cut-down test-set study: reference vs candidate on the 200 test questions, 1 run, and the two baselines on a sample;
   - stability (3 runs) and the variations later;
   - the hand labels and the judge study.

   It gives the durations from Finding 7 and links the Source to `runs/pilot/README.md` for the limits. The table keeps the "Piece / What it produces / Rough size" form, and the Pilot row says it is done (with its date).
10. **Plain language and first-use explanations.** Across the report:
    - "95% Wilson intervals" becomes "95% confidence intervals".
    - "CIs overlap" becomes "the two confidence intervals overlap".
    - "p95" and "95th-percentile" are explained once ("the time 95 of every 100 calls beat").
    - Cohen's kappa is explained once ("agreement with the human labels after allowing for agreement by chance; 0.6 or more is usually read as substantial").
    - McNemar is explained once ("a paired test that only looks at the questions where the two systems disagree").
    - The judge, the rubric, temperature, reasoning effort, tokens (input, output, reasoning), "variation" (what the code calls an ablation), baselines, and tuning vs test questions are each explained at first use.

    Section 11 lists each of these terms with a one-line meaning, plus "confidence interval", "pass rate", "p-value", "self-preference" and "provisional". The slice 12 and 13 strings in Finding 9 are kept verbatim, each in one run. "219 offline tests" becomes the actual total after this slice, written as "<N> offline tests (at the time of writing)". The `docProps/core.xml` modified date becomes `2026-12-16T12:00:00Z`.
11. **How the account limits are framed.** Everywhere they appear (README, report, `runs/pilot/README.md`, wiki):
    - The study tests the models as Groq serves them on its free tier, the setting a small team would start from, and the design is sized to fit it: 200 test questions, cached answers, and a runner that stops cleanly at the daily limit and resumes the next day.
    - The limits are stated plainly where they matter: why the main run takes days (Section 07, README "How to run"), and why the reference's pilot latency is not representative (Section 05.6).
    - No sentence that mentions the free tier may present it as a way to avoid spending money or as a cost decision. No reason is given beyond the ones above.

### Word report: navigation and traceability
12. **Contents page.**
    - Right after the cover and its page break, there is a "Contents" heading (not numbered, not `Heading1`), then one paragraph per numbered section: the two-digit number, the title as an internal hyperlink (`<w:hyperlink w:anchor="sec_NN" w:history="1">` with the `Hyperlink` run style), and a one-line description in muted text. Then a page break.
    - `section()` wraps its `Heading1` paragraph content in `<w:bookmarkStart w:id="NN" w:name="sec_NN"/>` … `<w:bookmarkEnd w:id="NN"/>`, with ids unique in the document.
    - There are no page numbers and no `updateFields` (Decision 1).
13. **Source lines.**
    - Directly after every figure caption, and directly after the cover tiles, the bars table, the pilot cost explanation and the "What runs next" table, there is one paragraph that starts with "Source: " and has at least one external hyperlink.
    - Links use `https://github.com/gshresta-codes/LLM-eval/blob/main/<path>` for files (with `#L<a>-L<b>` for code ranges), `.../tree/pilot-2026-12-16` for the pilot code, `.../commit/ace02e69d45b7692cff4a023b0fe51375d5c717b` for the commit, and `.../actions/runs/49686540098` for the run.
    - The link text is the path or a short label ("Actions run of 16 Dec 2026").
    - External hyperlinks are `<w:hyperlink r:id="rIdLinkN">` with relationships of `TargetMode="External"` added to `document.xml.rels` next to the figure relationships.
    - Line ranges are computed at build time from anchors, never typed by hand: `BARS = {` to its closing `}` in `criteria.py`, and `PRICES = {` to its closing `}` in `config.py`.

    Minimum mapping:

    | Result | Source links |
    |---|---|
    | Pipeline diagram | `run_experiments.py`, `summarize.py` |
    | Interval chart (fig 2) | `report/data/gate-dev.json`, `metrics.py` |
    | Gate squares and latency (figs 3, 4) | `report/data/gate-dev.json` |
    | Price chart, cost text | `config.py#L..` (PRICES) |
    | Bars table and `criteria.py` excerpt | `criteria.py#L..` (BARS) |
    | Cover tiles and every pilot figure | `runs/pilot/summary.json` and/or the run files, `runs/pilot/summary.md`, and the tag |
    | Pilot latency | also `llm_client.py` (timing) and `runs/pilot/README.md` (limits) |
    | What runs next | `runs/pilot/README.md`, `run_experiments.py` |

### Figures
14. **Four pilot charts** in `charts.py`, in the existing style: the validated palette, candidate in `S1` and reference in `S2` as in fig 5, direct labels on every mark, status never shown by colour alone (fails get a cross glyph and a word), and no hard-coded pilot values. Every value is read from `<pilot dir>/summary.json` and the run files, resolved as `<pilot dir>/<file name>`. Bars are read from `criteria.py` with `ast.literal_eval` on the `BARS` assignment.
    - `fig6_pilot_passrate`: one interval row per system: point, 95% CI, and the label "<passed>/<n> = <rate>%, interval <lo>–<hi>%".
    - `fig7_pilot_squares`: two blocks (reference, candidate) of 8 groups × 5 squares, in the same group order and names as fig 3. Failed squares carry a cross and are labelled with the question id. There is a legend with words.
    - `fig8_pilot_cost`: for each system, a stacked horizontal bar of cost per 1k queries, split into input and output (mean tokens × price / 1000), with direct labels on both parts and the total. There is a dashed line at the cost a 40% cut would need (reference per 1k × (1 − `cost_cut_min`)), labelled with its value. The mean input and output tokens go in the row labels.
    - `fig9_pilot_latency`: per-call columns in run order, one row per system on a shared seconds axis, with a dashed line at `p95_latency_ms_max` and direct p50/p95 labels. An annotation is computed from the data: the number of leading reference calls under the bar, and the min–max of the rest.
15. **Three file excerpts** (Decision 2): `snap1_pilot_criteria`, `snap2_criteria_bars` and `snap3_pilot_manifest`. Each has a header bar with the repo path and the line range, and the text comes from the committed file at build time. `snap2` goes in Section 03 next to the bars table, and `snap1` and `snap3` in Section 05.

### Build, tests and docs
16. **Build interface.**
    - `build_report.build(gate, out, png_dir=None, pilot=ROOT / "runs" / "pilot")` and a CLI `--pilot` option.
    - `charts.py <gate dir> <out dir> [<pilot dir>]` and `layout.py <template> <png dir> <out dir> [<pilot dir>]`. The last argument is optional and defaults to the repo's `runs/pilot`.
    - Building twice from the same inputs still gives byte-identical files.

    Existing tests change only as follows:
    - `tests/test_report.py`: `FIGURES` lists all 12 names. The first test becomes `test_charts_write_every_figure` and asserts `len(FIGURES)` pages and `.size` files. The second asserts `doc.count("<wp:inline") == len(FIGURES)`.
    - `tests/test_empty_answers.py`: `CRITERIA_SHA256` is set to the new hash, with a comment saying that slice 14 changed the docstring and `HYPOTHESES` only, and that the bars are pinned in `tests/test_pilot_report.py`.

    No other existing test changes.
17. **README.**
    - The "Result:" line becomes a provisional pilot line with the decision and the main run still pending.
    - Add "## Hypotheses" (Req 4).
    - "## Results" gains "### Pilot (provisional, 16 December 2026)": a small table with both systems' pass rate and CI, p50/p95, cost per 1k and cut, the misses by id, McNemar p and the difference CI. Every percentage and dollar figure in it appears verbatim in `runs/pilot/summary.md`. It also says what the pilot means and does not mean, and has a Source link to `runs/pilot/summary.md` and `runs/pilot/README.md`.
    - Replace the 14,400 sentence with the measured limits and the durations from Finding 7, framed as in Req 11.
    - "The study, step by step" shows the cut-down main run as the next step, labelled as the plan: `python run_experiments.py --name main --split test --runs 1 --systems gptoss120b-default gptoss20b-cautious-fewshot`. The 3-run, all-ablations command is kept and labelled "later".
    - The Status table moves the pilot to Done.
    - The Project layout table gains `runs/pilot/` and `report/`.
18. **`report/README.md`.** Update it for:
    - 12 images: 9 charts, 4 of them from `runs/pilot`, plus 3 file excerpts;
    - `--pilot`;
    - why there are no page numbers;
    - how to check the file in Word (manual, PowerShell COM);
    - the rule that pilot numbers come from `runs/pilot`, never typed into `layout.py`.
19. **Wiki.**
    - `docs/wiki/Slice-14-Pilot-Report.md` follows the format of `Slice-13-Empty-Answers.md`: a title line, an intro, "## What changed" (including the `dirty` finding, the page-number and screenshot decisions, and the 14,400 fix), "## Acceptance criteria" (a table naming every `test_a*` method in `tests/test_pilot_report.py` in backticks) and "## Open points".
    - `Home.md` gains the hypotheses (Req 4) and the line `- Slice 14: [[Pilot results and report review|Slice-14-Pilot-Report]] (provisional dev-set pilot, contents and sources in the report, hypotheses written down)`.
    - `sync_wiki.build()` puts the hypotheses in the Home intro. Its existing Home lines, table and footer are otherwise unchanged.
20. **Writing.** Plain, specific and human. No filler ("delve", "robust", "comprehensive", "it's worth noting", "in conclusion"). Short sentences. Numbers with units.

## Acceptance criteria
All tests are offline, in the new file `tests/test_pilot_report.py`.
- Report tests build with placeholder PNGs (`tiny_png` for every name in `tests.test_report.FIGURES`) and also check the committed `LLM_Evaluation_Report.docx`.
- "Document text" means the run texts joined per `<w:p>` paragraph.
- "Normalized" means `" ".join(s.split())`.
- `run_texts` comes from `tests.test_cost` and `unused_imports` from `tests.test_rate_limits`. Import them; do not copy them.
- An "altered pilot copy" is `runs/pilot` copied to a temp folder, where the candidate's `hf-010` row has `passed: true`, the candidate `pass_rate` is 0.925 with `ci` [0.80, 0.97], and its `mean_tokens.prompt` is 200.

| # | Check | Req |
|---|---|---|
| A1 | The five pilot files and `runs/pilot/README.md` exist. No `.gitignore` line matches `runs/pilot` or `runs/`. The manifest's `files` match the two run files. No file in `runs/pilot` contains `gsk_`. `summarize.summarize(ROOT/"runs/pilot")` gives the same `pass_rate`, `ci`, `latency.p50/p95`, `cost.per_1k`, `paired` and the same `met` per criterion as the committed `summary.json`. The reference run file has `dirty: false`; the candidate file and the manifest have `dirty: true`. `runs/pilot/README.md` contains the Actions run URL, `pilot-2026-12-16`, `ace02e69d45b7692cff4a023b0fe51375d5c717b`, `b8dd0b1`, "100 requests", "8,000 tokens" and an explanation containing "dirty". | 1, 2 |
| A2 | `charts.py` on the repo's `runs/pilot` writes the 12 pages in `FIGURES`. `charts.py` source contains none of `97.5`, `90.0`, `0.1274`, `0.0816`, `6427`, `321.8`, `136.8`, `35.9`, `hf-010`, `rag-003`. On the altered pilot copy, `fig6_pilot_passrate.html` contains `37/40` and `92.5%`, and no longer contains `36/40`; `fig7_pilot_squares.html` no longer labels `hf-010` as failed. | 14 |
| A3 | `fig8_pilot_cost.html` contains, to 4 decimals, each system's input part, output part and total, computed in the test from `summary.json` `mean_tokens` × `prices.table` / 1000. Each total equals `cost.per_1k` rounded. The target value `ref per_1k × 0.6` ($0.0764) is there too. On the altered copy, the candidate's input part changes. | 14 |
| A4 | `fig7_pilot_squares.html` labels exactly the failing ids from the run files (`rag-003` for the reference; `hf-010`, `hf-022`, `fp-015`, `if-010` for the candidate). The number of cross glyphs equals the number of failures (5), and the legend has the words "Passed" and "Failed". `fig9_pilot_latency.html` shows both systems' p50 and p95 from `summary.json`, and the 2 s line value comes from `BARS`. | 14 |
| A5 | Contents: every `w:hyperlink w:anchor` has a `w:bookmarkStart` with that name. Every bookmarkStart has a matching `bookmarkEnd` id, and the ids are unique. Every `Heading1` paragraph contains a `sec_NN` bookmark. The contents has exactly one link per `Heading1` (11), in order. "Contents" comes after the cover tiles and before the first `Heading1`. `settings.xml` has no `updateFields`, and there is no `PAGEREF` or `TOC` field. Checked on the placeholder build and the committed docx. | 12 |
| A6 | External links: every `w:hyperlink r:id` resolves to a relationship with `TargetMode="External"` and an `https://` target. Every `.../blob/main/<path>` target names a file that exists in the repo. Every `#L<a>-L<b>` is within the file's length. The `criteria.py` anchor equals the computed `BARS = {` … `}` lines, and the `config.py` anchor equals the `PRICES` lines. The Actions run URL, the tag URL and the commit URL each appear at least once. | 13 |
| A7 | Source lines: the paragraph after every figure caption starts with "Source: " and contains an external hyperlink, so there are as many such paragraphs as `<wp:inline` drawings (12). A Source paragraph also appears after the cover tiles (before the first page break), linking `runs/pilot/summary.json` or `summary.md`. The Source after the bars table links `criteria.py`, and every Source paragraph in Section 05 links into `runs/pilot` or the tag. | 13 |
| A8 | Pilot text from data: a build on the altered copy shows "37 / 40" in the cover tile and "92.5%" in Section 05, and not "36 / 40". Section 05's miss paragraphs name exactly the failing ids from the run files. Section 05 contains "Provisional", "40 tuning questions", "not statistically significant", "not representative", and the p-value as formatted from `summary.json` (`0.375`). The text contains no "without the examples" or "without few-shot" cost claim. | 6, 8 |
| A9 | Hypotheses: `criteria.HYPOTHESES` has 2 strings starting "H1 (the swap):" and "H2 (the judge):", each with no `*`, `` ` ``, `&` or curly quote. Each normalized string appears in normalized `README.md`, `DATASET.md`, `docs/wiki/Home.md`, `sync_wiki.build("o/r")["Home"]` (with `slice_prs` patched to return `[]`), the placeholder-build document text and the committed docx text. The phrases "3 points lower", "10 points", "5% of", "under 2 seconds", "less than 3 points", "at least 40% less", "at least 0.6" and "under 0.2" appear and are derived in the test from `BARS`. `criteria.BARS` equals the pinned dict, and `QUALITY_BARS`, `MUST_MEASURE`, `CANDIDATE` and `REFERENCE` are unchanged. The sentence "The wording was added after the pilot; no bar changed." appears in each of the six places. | 3, 4 |
| A10 | Framing: in `README.md`, `DATASET.md`, `report/layout.py`, `report/README.md`, `runs/pilot/README.md`, `docs/wiki/Home.md`, `docs/wiki/Slice-14-Pilot-Report.md`, `criteria.py` and the docx text, no sentence (split on `[.!?]\s`) that contains "free tier" (case-insensitive) matches `\b(money\|spend\w*\|pay\|paid\|paying\|budget\|afford\w*\|cost us\|costs us\|free of charge)\b`. The README no longer contains "14,400" or "plan on two days", and it contains "100 requests" and "8,000 tokens". Section 05 and Section 07 of the docx each state the limits ("100 requests"). | 11, 17 |
| A11 | README: a "### Pilot (provisional" subsection exists. Every `\d+\.\d%` and `\$\d+\.\d{4}` in it appears verbatim in `runs/pilot/summary.md`. It links `runs/pilot/summary.md`. It contains "provisional", "not statistically significant", "200 test questions" and "1 run". The cut-down command and "later" are in "The study, step by step". The slice 11 to 13 README strings (Finding 9) are still present. | 17 |
| A12 | Plain language: the docx has no "Wilson", "CIs overlap" or "ablation" outside Section 11. Section 11 contains each of "Confidence interval", "Judge", "Rubric", "Pass rate", "p95", "McNemar", "p-value", "Cohen's kappa", "Self-preference", "Variation (ablation)", "Tuning questions", "Tokens", "Reasoning", "Temperature", "Baseline" and "Provisional". The slice 12 and 13 strings each still sit in one run. `layout.py` keeps "(which covers the model's reasoning as well as its answer), no system prompt" and "fourteen". | 10 |
| A13 | Build: two placeholder builds are byte-identical. The committed docx contains `word/media/<name>.png` for every name in `FIGURES`, the "Pilot results (provisional)" heading and the contents links, which proves it was rebuilt. `build_report.main(["--help"])` lists `--pilot`. | 16 |
| A14 | Wiki: `Slice-14-Pilot-Report.md` has the three headings and names every `test_a*` method in this file in backticks. `Home.md` contains `\|Slice-14-Pilot-Report]]`. The page name matches `sync_wiki.SLICE_PAGE`. | 19 |
| A15 | Lint stand-in: `unused_imports` finds nothing in `report/charts.py`, `report/layout.py`, `report/build_report.py`, `scripts/sync_wiki.py`, `criteria.py` and `tests/test_pilot_report.py`. Lines in `tests/test_pilot_report.py` stay within 110 characters. | all |
| A16 | The full suite passes with `python3 -m unittest discover -s tests -t .`: the 224 existing tests (with only the two edits in Req 16) plus the new ones. | all |

Suggested test names: `test_a1_pilot_files_committed`, `test_a2_figures_read_pilot_data`, `test_a3_cost_figure_parts`, `test_a4_squares_and_latency`, `test_a5_contents_bookmarks`, `test_a6_external_links`, `test_a7_source_lines`, `test_a8_pilot_text_from_data`, `test_a9_hypotheses_identical`, `test_a10_limits_framing`, `test_a11_readme_pilot`, `test_a12_plain_language`, `test_a13_build_reproducible`, `test_a14_wiki_and_home`, `test_a15_no_unused_imports`.

Manual checks (verify-worker, not unit tests):
- Open the committed docx in Word through PowerShell COM (`Word.Application`, `Documents.Open`, `ExportAsFixedFormat` to PDF in a temp folder). There should be no repair prompt. Each contents link should land on its section, and the figures should be legible.
- Read Sections 01, 05 and 07 aloud for plain language.
- Click the Actions run URL once in a browser to confirm it is the pilot run.

## Technical approach
- **`criteria.py`**: add the docstring paragraph and `HYPOTHESES` (two parenthesised string literals, each line ≤ 110 chars). Nothing else changes.
- **`report/charts.py`**:
  - Add `ROOT`, an optional third argument `PILOT`, and small helpers:
    - `load_pilot(dir)` returns the summary, the manifest and `{sid: rows}`, resolving files by name;
    - `bars()` uses `ast` to find `BARS` in `ROOT/criteria.py` and runs `literal_eval` on it;
    - `block_lines(path, start_pattern)` returns `(a, b)` for a `{`…`}` block;
    - `excerpt_page(name, path, a, b)` renders a code view, and `md_table_page(name, path, heading)` parses one pipe table under a `## heading` and renders it.
  - Add the four pilot figures and three excerpts. The existing five figures are unchanged.
  - The module docstring says which figures read which file.
- **`report/layout.py`**:
  - Read `PILOT` (optional 4th argument) and `ROOT`, load the summary and run files, and read `HYPOTHESES` and `BARS` with `ast`.
  - Add the helpers:
    - `link(text, url)` adds a `rIdLinkN` external relationship to `RELS` and returns a hyperlink run;
    - `anchor_link(text, name)`;
    - `source(*links)` returns the "Source: " paragraph;
    - `blob(path, lines=None)` builds the URL;
    - `section()` gains bookmarks and records `(number, title, description)`.
  - Build the contents block after all sections are known and insert it at a placeholder index in `B`, after the cover.
  - Rewrite the text as in Reqs 5 to 11, keeping the Finding 9 strings verbatim and in single runs (no `**bold**` across them).
- **`report/build_report.py`**: add the `pilot` argument and `--pilot`, and pass it to both scripts. Keep packaging and reproducibility as they are.
- **`scripts/sync_wiki.py`**: put the repo root on `sys.path`, `from criteria import HYPOTHESES`, and add the two strings and the follow-up sentence to the Home `lines` after the intro paragraph.
- **Docs**: `README.md`, `DATASET.md`, `docs/wiki/Home.md`, `docs/wiki/Slice-14-Pilot-Report.md`, `report/README.md`, `runs/pilot/README.md`, as described in the requirements.
- **Rebuild**: `python3 report/build_report.py` (Edge under WSL), then commit `LLM_Evaluation_Report.docx`.
- Keep it simple: no new dependencies, no new modules outside `tests/`, no fields in Word.

## Slices
1. **14 Pilot results and report review** (one PR, built on `slice/13-empty-answers`; merges after PR #19). ✅

   Files:
   - `runs/pilot/*` (5 files plus `README.md`)
   - `criteria.py`, `README.md`, `DATASET.md`
   - `report/charts.py`, `report/layout.py`, `report/build_report.py`, `report/README.md`, `LLM_Evaluation_Report.docx`
   - `scripts/sync_wiki.py`, `docs/wiki/Home.md`, `docs/wiki/Slice-14-Pilot-Report.md`
   - `tests/test_pilot_report.py`, `tests/test_report.py`, `tests/test_empty_answers.py` (the hash only)

   Suggested order inside the session:
   1. Commit `runs/pilot/` and write `runs/pilot/README.md` (A1).
   2. Add the hypotheses to `criteria.py`, the hash edit, the README, `DATASET.md`, Home and `sync_wiki` (A9).
   3. Add the pilot charts and the excerpts in `charts.py`; extend `FIGURES` (A2 to A4).
   4. In `layout.py`: links, bookmarks, contents, Source lines (A5 to A7).
   5. In `layout.py`: the pilot section, the rewrite, and the glossary (A8, A10, A12).
   6. Update the README results, limits and plan (A10, A11).
   7. Rebuild the docx and do the manual Word check (A13).
   8. Wiki page, lint, full suite (A14 to A16).

   Check: A1 to A16 pass, and the manual checks are done.

## Deployment notes
- **Branch name.** Push this work as `slice/14-pilot-report`, not `docs/pilot-report`. Otherwise `sync_wiki.py` never publishes the Slice 14 page (Finding 8). For example: `git branch -m docs/pilot-report slice/14-pilot-report` before the first push. The base stays `slice/13-empty-answers`. After #19 merges, retarget the PR to `main`.
- **Tag.** The Source links rely on `pilot-2026-12-16` being on GitHub. Check with `git ls-remote --tags origin pilot-2026-12-16`, and push it if it is missing (`git push origin pilot-2026-12-16`). Ask before pushing. If `tmp/pilot` is deleted, the tag is the only thing that keeps commit `ace02e69` reachable.
- **Links resolve after merge.** The `blob/main/...` links (including `runs/pilot/...`) return 404 until this PR is on `main`. That is expected.
- **No new env vars, secrets, Docker or workflow changes.** `tests.yml` picks up the new test file on its own. Nothing calls Groq. The `gate` and `models` checks may run because `criteria.py` changed. Neither changes behaviour.
- **Rebuilding the report** needs a Chromium-based browser (Edge under WSL is found automatically). Commit the rebuilt `.docx`. The Word COM check is manual and local only.
- **The wiki Home intro** changes when `wiki-sync.yml` next runs on `main` after merge.

## Open questions (with defaults)
1. **Page numbers on the contents page?** Default: no. Use links and one-line descriptions (Decision 1). Revisit only if the report is printed. If so, add a `TOC \h` field in a separate slice and accept that it is refreshed in Word by hand.
2. **A real screenshot of the Actions run page?** Default: no, use the rendered manifest excerpt and the link (Decision 2). If wanted, capture it once by hand and commit it as `report/data/actions-run-2026-12-16.png`, with a caption saying when it was captured. The build would embed it as a static file.
3. **Branch rename.** Default: rename to `slice/14-pilot-report` (Deployment notes). The alternative is to teach `sync_wiki.py` about `docs/` branches, which is more code for one PR.
4. **Rate-limit evidence.** The 100 requests per model per day and 8,000 tokens per minute were measured by the author on 2026-12-15 and are not in the repo. Default: record them in `runs/pilot/README.md` with the date and the method ("Groq response headers"). TODO(author): add the exact header names and values if a record exists, and do not quote anything else.
5. **"Without few-shot the cut would be ~48–49%."** Default: do not say this. The repo shows only that equal token counts give about 49%, and that the prompt and examples add about 185 input tokens per question. If the candidate kept its shorter answers and used the reference's input length, the cut would be about 61%, so "48–49%" is not what the data says either way. Measuring the cautious prompt without examples would need a run.
6. **The `dirty` flag.** Default: document it (Req 2) and leave the code alone. A later slice could leave the experiment's own output folder out of the dirty check.
7. **Baselines "on a sample" in the main run.** Default: describe it as the plan only. No `--sample` flag exists, and `--slices` would bias the "I don't know" baseline. The main-run slice decides the sample and its size from the days left.
8. **Section 04 (13 Dec gate run) vs Section 05 (pilot).** Default: keep both. They are different runs, and the difference between them (Finding 12) is itself useful evidence.
