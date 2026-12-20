# Slice 14: Pilot results and report review

The dev-set pilot of 16 December 2026 (UTC) is now committed and published as a provisional result. The reference (gpt-oss-120b) and the candidate (gpt-oss-20b with the cautious prompt and two worked examples) answered the 40 tuning questions once each. The candidate passed 36 against 39, cut cost by 35.9% against a 40% bar, and the summary recommends keeping gpt-oss-120b, marked provisional. The same pass made the Word report easier to read and check: a contents page with links, a "Source:" line under every result, rendered excerpts of committed files, plain words in place of jargon, and the two hypotheses written down once in `criteria.py` and copied word for word everywhere they appear.

## What changed

- **Pilot files (`runs/pilot/`).** The five files the run wrote (manifest, two result files, `summary.json`, `summary.md`) are committed unchanged. A new `runs/pilot/README.md` says what ran (`python run_experiments.py --name pilot --split dev --runs 1`, 160 calls), where (the Actions run, the tag `pilot-2026-12-16`, commit `ace02e69`, which is slice 13's tip `b8dd0b1` plus a temporary workflow file), the Groq limits read from response headers, how latency is timed, and one line per file.
- **Finding: why the manifest says `dirty: true`.** `eval_runner.git_commit()` marks a run dirty when `git status --porcelain` prints anything. `runs/pilot/` is not ignored, so once the first result file was written, every later check saw an untracked file. The first result file says `dirty: false`; the code that ran is exactly `ace02e69`. The flag logic is left alone (see Open points).
- **Hypotheses (`criteria.py`).** `HYPOTHESES` holds H1 (the swap) and H2 (the judge) as two plain strings that restate the bars in `BARS`. No bar changed. `README.md`, `DATASET.md` and the wiki Home page carry identical copies; the report reads them from `criteria.py` with `ast`, and `scripts/sync_wiki.py` imports them for the generated Home page. Each copy is followed by "These put into words the bars committed in criteria.py before any run. The wording was added after the pilot; no bar changed."
- **Report figures (`report/charts.py`).** Four pilot charts (pass rate with intervals, every question for both systems, cost split into input and output with the 40% target line, every call's response time) and three excerpts of committed files (the success-criteria table of `runs/pilot/summary.md`, the `BARS` block of `criteria.py`, the top of `runs/pilot/manifest.json`). Every pilot value is read from the pilot folder; the bars come from `criteria.py`. `charts.py` takes an optional pilot folder.
- **Report text (`report/layout.py`).** Eleven sections, with a new "Pilot results (provisional)" section and "What runs next" rewritten as a plan sized to the account limits. Every pilot number in the text is formatted from the pilot folder at build time; only the explanations of the misses are hand-written. Terms are explained at first use, and Section 11 is a short glossary. The test count line reads "239 offline tests (at the time of writing)".
- **Decision: a contents page with links and no page numbers.** Page numbers need a Word field the build cannot fill in without Word; the committed file would show placeholders or prompt to update fields. Each section heading carries a bookmark, and the contents page links to it with a one-line description. The footer already shows "page X / Y".
- **Decision: excerpts are rendered by our own code; github.com is never screenshotted.** A live page needs the network, changes layout and its logs expire. The excerpts are drawn from the committed files in a GitHub-like frame, so they are deterministic and offline, and each caption says it is rendered from the committed file. The Actions run is linked instead.
- **Source lines.** Every figure caption, the cover tiles, the bars table, the pilot cost explanation and the "What runs next" table are followed by a "Source:" paragraph with links to the files on GitHub (`blob/main/...`), the tag, the commit and the Actions run. Line ranges for `BARS` and `PRICES` are found at build time.
- **The 14,400 fix.** The README said Groq allowed 14,400 requests a day, so the full study would take two days. The headers read on 2026-12-15 showed 100 requests per model per day and 8,000 tokens per minute. The README now gives those limits and the durations they imply: 1 day for the pilot, about 4 days for the cut-down test-set run, about 48 days of judge quota for the original 3-run design. The limits are described as a condition of the study (the models as Groq serves them on its free tier, the setting a small team would start from), not as a cost choice.
- **Build (`report/build_report.py`).** `build(gate, out, png_dir=None, pilot=runs/pilot)` and a `--pilot` option. Two builds from the same inputs are still byte-identical.
- **README.** A provisional result line, a "Hypotheses" section, a "Pilot (provisional, 16 December 2026)" results table (every figure copied from `runs/pilot/summary.md`), the cut-down main run as the next step with the 3-run command kept as "later", the pilot moved to Done, and `runs/pilot/` and `report/` in the project layout.

## Acceptance criteria

All in `tests/test_pilot_report.py`, offline. Report checks run on a build with placeholder images and on the committed `LLM_Evaluation_Report.docx`.

| # | Criterion | Verified by |
|---|---|---|
| A1 | Pilot files committed and not ignored, no key material, `summarize.py` reproduces the committed summary, `dirty` flags as described, README facts | `test_a1_pilot_files_committed` |
| A2 | The 12 images are written; no pilot value typed in `charts.py`; an altered pilot copy changes the figures | `test_a2_figures_read_pilot_data` |
| A3 | Cost figure parts and totals match `summary.json` and the prices; the 40% target is $0.0764 | `test_a3_cost_figure_parts` |
| A4 | The squares figure labels exactly the failing ids with one cross each and a worded legend; the latency figure shows p50, p95 and the bar from `BARS` | `test_a4_squares_and_latency` |
| A5 | Contents links match the section bookmarks, one per heading, in order; no page-number fields | `test_a5_contents_bookmarks` |
| A6 | External links resolve to existing files and correct line ranges; run, tag and commit URLs present | `test_a6_external_links` |
| A7 | A Source line after every figure caption, the cover tiles, the bars table, the pilot cost text and the plan table | `test_a7_source_lines` |
| A8 | Pilot text comes from the data (altered copy shows 37 / 40 and 92.5%); miss paragraphs match the failing ids; no cost claim without the examples | `test_a8_pilot_text_from_data` |
| A9 | Hypotheses identical in all six places, phrases derived from `BARS`, bars unchanged | `test_a9_hypotheses_identical` |
| A10 | The account limits are framed as a study condition in every file; 14,400 gone; limits stated in README and Sections 05 and 07 | `test_a10_limits_framing` |
| A11 | README pilot subsection copies its figures from `summary.md`; cut-down command and "later" in the steps; slice 11 to 13 README strings kept | `test_a11_readme_pilot` |
| A12 | No "Wilson", "CIs overlap" or "ablation" outside the glossary; glossary terms present; slice 12 and 13 strings each in one run | `test_a12_plain_language` |
| A13 | Two builds byte-identical; the committed docx was rebuilt; `--pilot` in the help | `test_a13_build_reproducible` |
| A14 | This page names every test; Home links it; the page name matches the sync pattern | `test_a14_wiki_and_home` |
| A15 | No unused imports in changed files; test lines within 110 characters | `test_a15_no_unused_imports` |
| A16 | Full suite passes | `python3 -m unittest discover -s tests -t .` |

## Open points

- **The `dirty` flag.** A later slice could leave the experiment's own output folder out of the dirty check, so a clean run is recorded as clean.
- **Page numbers on the contents page.** Revisit only if the report is printed; that would need a `TOC` field refreshed in Word by hand.
- **Baselines on a sample in the main run.** There is no `--sample` option, and `--slices` would bias the "I don't know" baseline. The main-run slice decides the sample and its size from the days left.
- **The cut without the worked examples is unknown.** The pilot shows the cautious prompt and examples add about 185 input tokens per question, but not how that splits between them. Measuring it would need a run.
- **The reference's pilot latency** looks like throttling under the account limits. The test-set run will show whether it repeats.
- **The `blob/main/...` links** in the report return 404 until this branch is merged into `main`.
