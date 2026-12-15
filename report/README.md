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
| `charts.py` | The five figures as SVG. Figures 3 and 4 read the gate result; 1, 2 and 5 use numbers written in the file. |
| `data/gate-dev.json` | The CI regression-check result the report quotes (run of 13 December 2026). |
| `template/` | The Word package the layout starts from: styles, numbering, footer and settings. |

## Changing the report

- **Text:** edit `layout.py`, then rebuild.
- **A newer gate run:** download the `dev.json` artifact from the eval-gate workflow, then run
  `python report/build_report.py --gate path/to/dev.json`. Figures 3 and 4 update from it. The text
  quotes some of the same numbers (38 of 40, 2.6 s, the two misses), so check `layout.py` agrees.
- **After the main run:** the results section still has to be written by hand from `runs/main/summary.md`.

The build doesn't open Word, so open the file and look through it before committing. Building twice
from the same inputs gives the same file.

`tests/test_report.py` builds the report with placeholder images, so it runs in CI without a browser.
