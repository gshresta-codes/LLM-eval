# Report generator

Builds `LLM_Evaluation_Report.docx` in the repo root.

```bash
python report/build_report.py
```

You need Python 3.10+ and a Chromium-based browser (Chrome, Chromium or Edge) to turn the charts into
images. The script looks for one on your PATH, or you can set `CHROME=/path/to/browser`. Under WSL it
also finds Edge or Chrome installed on Windows. No other packages are needed.

## What's in this folder

| File | What it holds |
|---|---|
| `build_report.py` | The one command. It draws the charts, screenshots them, lays out the document and zips it. |
| `layout.py` | All the words in the report, plus the theme (fonts, colours, tables, callouts). |
| `charts.py` | The 12 images as SVG: 9 charts and 3 file excerpts. `fig3_units` and `fig4_latency` read the gate result; `fig1_pipeline`, `fig2_uncertainty` and `fig5_price` use numbers written in the file; the 4 pilot charts (`fig6_` to `fig9_`) read `runs/pilot`. The figure numbers in the document follow the order the figures appear, not these file names. The 3 excerpts are drawn from committed files (`runs/pilot/summary.md`, `criteria.py`, `runs/pilot/manifest.json`) in a code-view frame, with line ranges found at build time. |
| `data/gate-dev.json` | The CI regression-check result the report quotes (run of 13 December 2026). |
| `../runs/pilot/` | The dev-set pilot of 16 December 2026. The pilot section, its charts and the cover tiles read it. |
| `template/` | The Word package the layout starts from: styles, numbering, footer and settings. |

## Changing the report

- **Text:** edit `layout.py`, then rebuild.
- **A newer gate run:** download the `dev.json` artifact from the eval-gate workflow, then run
  `python report/build_report.py --gate path/to/dev.json`. `fig3_units` and `fig4_latency` update from it. The text
  quotes some of the same numbers (38 of 40, 2.6 s, the two misses), so check `layout.py` agrees.
- **Pilot numbers come from `runs/pilot`, never from `layout.py`.** Every pilot number in the text, the tiles
  and the charts is formatted at build time from `summary.json`, `manifest.json` and the run files. Only the
  explanations of the misses are written by hand, and a test checks their question ids against the data.
  `python report/build_report.py --pilot path/to/experiment` builds the same report from another folder.
- **Sources:** every figure caption is followed by a "Source:" line that links the committed file on GitHub.
  Line ranges (the `BARS` block of `criteria.py`, `PRICES` in `config.py`) are found from anchors at build
  time, so they stay right when the files change. The `blob/main/...` links work once the files are on `main`.
- **After the main run:** the results section still has to be written by hand from `runs/main/summary.md`.

## Why the contents page has no page numbers

Page numbers would need a Word field (`PAGEREF` or `TOC`). The build cannot compute the field's value
without Word, so the committed file would show placeholders until someone presses F9, or it would set
`updateFields`, which makes Word prompt on open and stays stale in other viewers. The contents page instead
links each section heading and gives one line on what it holds. The footer shows "page X / Y", and Word's
navigation pane lists every section.

## Checking the file in Word

The build doesn't open Word. Check it by hand before committing, for example from PowerShell on Windows:

```powershell
$word = New-Object -ComObject Word.Application
$doc = $word.Documents.Open("C:\path\to\LLM_Evaluation_Report.docx", $false, $true)   # read-only
$doc.ComputeStatistics(2)                     # number of pages
$doc.SaveAs2("$env:TEMP\report.pdf", 17)      # PDF, to look through the pages
$doc.Close($false); $word.Quit()
```

There should be no repair prompt, each contents link should land on its section, and the figures should
be legible.

Building twice from the same inputs gives the same file.

`tests/test_report.py` builds the report with placeholder images, so it runs in CI without a browser.
