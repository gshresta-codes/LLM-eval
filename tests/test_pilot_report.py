"""Slice 14: the committed pilot, the report's pilot section, contents and sources, and the hypotheses.

All offline. Report builds use placeholder PNGs; the committed LLM_Evaluation_Report.docx is checked too.
"""

import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import criteria
import summarize
from tests.test_cost import run_texts
from tests.test_rate_limits import unused_imports
from tests.test_report import FIGURES, tiny_png

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "report"))
sys.path.insert(0, str(ROOT / "scripts"))
import build_report  # noqa: E402
import sync_wiki  # noqa: E402

PILOT = ROOT / "runs" / "pilot"
DOCX = ROOT / "LLM_Evaluation_Report.docx"
REPO = "https://github.com/gshresta-codes/LLM-eval"
RUN_URL = f"{REPO}/actions/runs/49686540098"
TAG_URL = f"{REPO}/tree/pilot-2026-12-16"
COMMIT = "ace02e69d45b7692cff4a023b0fe51375d5c717b"
FOLLOW_UP = "The wording was added after the pilot; no bar changed."
PINNED_BARS = {"quality_max_drop": 0.03, "slice_max_drop": 0.10, "confident_wrong_max": 0.05,
               "judge_kappa_min": 0.6, "judge_bias_max": 0.2, "p95_latency_ms_max": 2000,
               "cost_cut_min": 0.40, "stability_spread_max": 0.03}
ID = r"(?:[a-z]+-\d{3}|q\d{3})"
MONEY = re.compile(r"\b(money|spend\w*|pay|paid|paying|budget|afford\w*|cost us|costs us|free of charge)\b",
                   re.I)
GLOSSARY = ("Confidence interval", "Judge", "Rubric", "Pass rate", "p95", "McNemar", "p-value",
            "Cohen's kappa", "Self-preference", "Variation (ablation)", "Tuning questions", "Tokens",
            "Reasoning", "Temperature", "Baseline", "Provisional")
SLICE_12_13_TEXT = ("At least 40% cheaper", "Settled before the main run", "Prices change",
                    "covers hidden reasoning as well as the answer", "fourteen small, reviewed steps",
                    "a tight token limit (which covers the model's reasoning as well as its answer), ")


def norm(s: str) -> str:
    return " ".join(s.split())


def load_rows(folder: Path) -> dict[str, list[dict]]:
    manifest = json.loads((folder / "manifest.json").read_text())
    return {f["system"]: json.loads((folder / Path(f["path"]).name).read_text())["results"]
            for f in manifest["files"]}


def failing(folder: Path) -> dict[str, set[str]]:
    return {sid: {r["id"] for r in rows if not r["score_result"]["passed"]}
            for sid, rows in load_rows(folder).items()}


def altered_copy(tmp: Path) -> Path:
    """runs/pilot with the candidate's hf-010 passed, pass rate 0.925 and 200 mean input tokens."""
    folder = tmp / "pilot"
    shutil.copytree(PILOT, folder)
    path = folder / f"{criteria.CANDIDATE}__run0.json"
    run = json.loads(path.read_text())
    for r in run["results"]:
        if r["id"] == "hf-010":
            r["score_result"]["passed"] = True
    path.write_text(json.dumps(run))
    summary = json.loads((folder / "summary.json").read_text())
    cand = summary["systems"][criteria.CANDIDATE]
    cand["pass_rate"], cand["ci"] = 0.925, [0.80, 0.97]
    cand["mean_tokens"]["prompt"] = 200
    (folder / "summary.json").write_text(json.dumps(summary))
    return folder


def run_charts(pilot: Path, out: Path) -> Path:
    art = out / "art"
    art.mkdir(parents=True)
    shutil.copy(ROOT / "report/data/gate-dev.json", art / "dev.json")
    subprocess.run([sys.executable, "-I", str(ROOT / "report/charts.py"), str(art), str(out / "c"),
                    str(pilot)], check=True, capture_output=True)
    return out / "c"


def build(tmp: Path, pilot: Path = PILOT, name: str = "report.docx") -> Path:
    png = tmp / "png"
    png.mkdir(exist_ok=True)
    for fig in FIGURES:
        tiny_png(png / f"{fig}.png")
    out = tmp / name
    build_report.build(ROOT / "report/data/gate-dev.json", out, png_dir=png, pilot=pilot)
    return out


class Doc:
    """The parts of a built .docx that the checks read."""

    def __init__(self, path: Path):
        with zipfile.ZipFile(path) as z:
            self.names = z.namelist()
            self.xml = z.read("word/document.xml").decode("utf-8")
            self.rels = z.read("word/_rels/document.xml.rels").decode("utf-8")
            self.settings = z.read("word/settings.xml").decode("utf-8")
        self.raw = re.findall(r"<w:p>(.*?)</w:p>", self.xml, re.S)
        self.paras = ["".join(run_texts(p)) for p in self.raw]
        self.text = "\n".join(self.paras)
        self.targets = dict(re.findall(r'Id="(rIdLink\d+)"[^>]*Target="([^"]+)"', self.rels))
        self.heads = [i for i, p in enumerate(self.raw) if 'w:pStyle w:val="Heading1"' in p]

    def links(self, i: int) -> list[str]:
        return [self.targets[r] for r in re.findall(r'<w:hyperlink r:id="([^"]+)"', self.raw[i])]

    def section(self, title: str) -> list[int]:
        """Paragraph indexes from the Heading1 with this title to the next one."""
        start = next(h for h in self.heads if self.paras[h] == title)
        later = [h for h in self.heads if h > start]
        return list(range(start, later[0] if later else len(self.raw)))

    def section_text(self, title: str) -> str:
        return "\n".join(self.paras[i] for i in self.section(title))


class TestPilotFiles(unittest.TestCase):
    def test_a1_pilot_files_committed(self):
        names = ("manifest.json", "summary.json", "summary.md", "README.md",
                 f"{criteria.REFERENCE}__run0.json", f"{criteria.CANDIDATE}__run0.json")
        for name in names:
            self.assertTrue((PILOT / name).is_file(), name)
        for line in (ROOT / ".gitignore").read_text().splitlines():
            self.assertNotIn(line.strip().rstrip("/"), ("runs", "runs/pilot", "runs/*"))
        manifest = json.loads((PILOT / "manifest.json").read_text())
        self.assertEqual(sorted(Path(f["path"]).name for f in manifest["files"]),
                         sorted(p.name for p in PILOT.glob("*__run*.json")))
        for path in PILOT.iterdir():
            self.assertNotIn("gsk_", path.read_text(encoding="utf-8"), path.name)

        committed = json.loads((PILOT / "summary.json").read_text())
        _, fresh = summarize.summarize(PILOT)
        for sid, s in committed["systems"].items():
            f = fresh["systems"][sid]
            self.assertEqual(f["pass_rate"], s["pass_rate"])
            self.assertEqual(f["ci"], s["ci"])
            for key in ("p50", "p95"):
                self.assertEqual(f["latency"][key], s["latency"][key])
            self.assertAlmostEqual(f["cost"]["per_1k"], s["cost"]["per_1k"])
        self.assertEqual(fresh["paired"], committed["paired"])
        self.assertEqual({c["criterion"]: c["met"] for c in fresh["criteria"]},
                         {c["criterion"]: c["met"] for c in committed["criteria"]})

        dirty = lambda name: json.loads((PILOT / name).read_text())["git_commit"]["dirty"]  # noqa: E731
        self.assertIs(dirty(f"{criteria.REFERENCE}__run0.json"), False)
        self.assertIs(dirty(f"{criteria.CANDIDATE}__run0.json"), True)
        self.assertIs(dirty("manifest.json"), True)
        readme = (PILOT / "README.md").read_text(encoding="utf-8")
        for text in (RUN_URL, "pilot-2026-12-16", COMMIT, "b8dd0b1", "100 requests", "8,000 tokens", "dirty"):
            self.assertIn(text, readme)
        self.assertIn("## Why `dirty` is `true`", readme)


class TestFigures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        cls.charts = run_charts(PILOT, tmp / "repo")
        cls.altered = run_charts(altered_copy(tmp), tmp / "alt")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def page(self, name: str, altered: bool = False) -> str:
        return ((self.altered if altered else self.charts) / f"{name}.html").read_text(encoding="utf-8")

    def test_a2_figures_read_pilot_data(self):
        self.assertEqual(sorted(p.stem for p in self.charts.glob("*.html")), FIGURES)
        self.assertEqual(len(list(self.charts.glob("*.size"))), len(FIGURES))
        source = (ROOT / "report/charts.py").read_text(encoding="utf-8")
        for typed in ("97.5", "90.0", "0.1274", "0.0816", "6427", "321.8", "136.8", "35.9", "hf-010",
                      "rag-003"):
            self.assertNotIn(typed, source)
        fig6 = self.page("fig6_pilot_passrate", altered=True)
        self.assertIn("37/40", fig6)
        self.assertIn("92.5%", fig6)
        self.assertNotIn("36/40", fig6)
        self.assertIn(">hf-010<", self.page("fig7_pilot_squares"))
        self.assertNotIn(">hf-010<", self.page("fig7_pilot_squares", altered=True))

    def test_a3_cost_figure_parts(self):
        summary = json.loads((PILOT / "summary.json").read_text())
        prices = summary["prices"]["table"]
        fig8 = self.page("fig8_pilot_cost")
        for s in summary["systems"].values():
            price, tok = prices[s["model"]], s["mean_tokens"]
            inp, out = tok["prompt"] * price["input"] / 1000, tok["completion"] * price["output"] / 1000
            for value in (inp, out, inp + out):
                self.assertIn(f"${value:.4f}", fig8)
            self.assertEqual(f"{inp + out:.4f}", f"{s['cost']['per_1k']:.4f}")
        ref_cost = summary["systems"][criteria.REFERENCE]["cost"]["per_1k"]
        target = ref_cost * (1 - criteria.BARS["cost_cut_min"])
        self.assertEqual(f"${target:.4f}", "$0.0764")
        self.assertIn("$0.0764", fig8)
        cand = summary["systems"][criteria.CANDIDATE]
        old_input = cand["mean_tokens"]["prompt"] * prices[cand["model"]]["input"] / 1000
        new_input = 200 * prices[cand["model"]]["input"] / 1000
        altered = self.page("fig8_pilot_cost", altered=True)
        self.assertNotIn(f"${old_input:.4f}", altered)
        self.assertIn(f"${new_input:.4f}", altered)

    def test_a4_squares_and_latency(self):
        fails = failing(PILOT)
        self.assertEqual(fails, {criteria.REFERENCE: {"rag-003"},
                                 criteria.CANDIDATE: {"hf-010", "hf-022", "fp-015", "if-010"}})
        fig7 = self.page("fig7_pilot_squares")
        labelled = re.findall(rf">({ID})<", fig7)
        self.assertEqual(sorted(labelled), sorted(i for ids in fails.values() for i in ids))
        self.assertEqual(fig7.count('class="cross"'), sum(len(ids) for ids in fails.values()))
        self.assertIn("Passed", fig7)
        self.assertIn("Failed", fig7)
        fig9 = self.page("fig9_pilot_latency")
        summary = json.loads((PILOT / "summary.json").read_text())
        for s in summary["systems"].values():
            self.assertIn(f"p50 {s['latency']['p50']:.0f} ms", fig9)
            self.assertIn(f"p95 {s['latency']['p95']:.0f} ms", fig9)
        self.assertIn(f"{criteria.BARS['p95_latency_ms_max'] / 1000:.0f} s bar for p95", fig9)


class TestReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        cls.built_path = build(tmp)
        cls.built = Doc(cls.built_path)
        cls.committed = Doc(DOCX)
        cls.altered = Doc(build(tmp, altered_copy(tmp), "altered.docx"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_a5_contents_bookmarks(self):
        for doc in (self.built, self.committed):
            starts = re.findall(r'<w:bookmarkStart w:id="(\d+)" w:name="([^"]+)"/>', doc.xml)
            ends = re.findall(r'<w:bookmarkEnd w:id="(\d+)"/>', doc.xml)
            ids = [i for i, _ in starts]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(sorted(ids), sorted(ends))
            names = {n for _, n in starts}
            anchors = re.findall(r'<w:hyperlink w:anchor="([^"]+)"', doc.xml)
            for a in anchors:
                self.assertIn(a, names)
            self.assertEqual(len(doc.heads), 11)
            expected = []
            for h in doc.heads:
                m = re.search(r'w:name="(sec_\d\d)"', doc.raw[h])
                self.assertIsNotNone(m, doc.paras[h])
                expected.append(m.group(1))
            self.assertEqual(anchors, expected)
            contents = doc.paras.index("Contents")
            tiles = next(i for i, p in enumerate(doc.paras) if p.startswith("240"))
            self.assertLess(tiles, contents)
            self.assertLess(contents, doc.heads[0])
            self.assertNotIn('w:pStyle w:val="Heading1"', doc.raw[contents])
            self.assertNotIn("updateFields", doc.settings)
            self.assertNotIn("PAGEREF", doc.xml)
            self.assertIsNone(re.search(r"instrText[^>]*>\s*TOC", doc.xml))

    def test_a6_external_links(self):
        lines = {}
        for path, start in (("criteria.py", "BARS = {"), ("config.py", "PRICES = {")):
            text = (ROOT / path).read_text().splitlines()
            a = next(i for i, line in enumerate(text) if line.startswith(start))
            b = next(i for i in range(a + 1, len(text)) if text[i].strip() == "}")
            lines[path] = f"#L{a + 1}-L{b + 1}"
        for doc in (self.built, self.committed):
            rels = re.findall(r"<Relationship [^>]*/>", doc.rels)
            for rid in re.findall(r'<w:hyperlink r:id="([^"]+)"', doc.xml):
                rel = next(r for r in rels if f'Id="{rid}"' in r)
                self.assertIn('TargetMode="External"', rel)
                self.assertRegex(rel, r'Target="https://')
            targets = list(doc.targets.values())
            for url in targets:
                m = re.match(rf"{REPO}/blob/main/([^#]+)(?:#L(\d+)-L(\d+))?$", url)
                if not m:
                    continue
                path = ROOT / m.group(1)
                self.assertTrue(path.is_file(), url)
                if m.group(2):
                    length = len(path.read_text(encoding="utf-8").splitlines())
                    self.assertLessEqual(int(m.group(2)), int(m.group(3)))
                    self.assertLessEqual(int(m.group(3)), length)
                    self.assertEqual(url.split("#")[1], lines[m.group(1)][1:], url)
            for path in lines:
                self.assertIn(f"{REPO}/blob/main/{path}{lines[path]}", targets)
            for url in (RUN_URL, TAG_URL, f"{REPO}/commit/{COMMIT}"):
                self.assertIn(url, targets)

    def test_a7_source_lines(self):
        for doc in (self.built, self.committed):
            figures = [i for i, p in enumerate(doc.raw) if "<wp:inline" in p]
            self.assertEqual(len(figures), len(FIGURES))
            for i in figures:
                self.assertTrue(doc.paras[i + 1].startswith("Figure "), doc.paras[i + 1])
                self.assertTrue(doc.paras[i + 2].startswith("Source: "), doc.paras[i + 1])
                self.assertTrue(doc.links(i + 2), doc.paras[i + 2])
            sources = [i for i, p in enumerate(doc.paras) if p.startswith("Source: ")]
            first_break = next(i for i, p in enumerate(doc.raw) if 'w:type="page"' in p)
            cover = [i for i in sources if i < first_break]
            self.assertEqual(len(cover), 1)
            self.assertTrue(any(u.endswith(("runs/pilot/summary.json", "runs/pilot/summary.md"))
                                for u in doc.links(cover[0])))
            table_cell = next(i for i, p in enumerate(doc.paras) if p == "At least 40% cheaper")
            after_table = next(i for i in sources if i > table_cell)
            self.assertTrue(any("/blob/main/criteria.py#L" in u for u in doc.links(after_table)))
            pilot = doc.section("Pilot results (provisional)")
            in_pilot = [i for i in sources if i in pilot]
            self.assertGreaterEqual(len(in_pilot), 6)
            for i in in_pilot:
                self.assertTrue(any("/runs/pilot/" in u or u == TAG_URL for u in doc.links(i)), doc.paras[i])
            cost_text = next(i for i in pilot if doc.paras[i].startswith("The candidate cost "))
            self.assertTrue(doc.paras[cost_text + 1].startswith("Source: "))
            nxt = doc.section("What runs next")
            table_end = max(i for i in nxt if doc.paras[i].startswith("Later"))
            src = next(i for i in sources if i > table_end)
            self.assertTrue(any(u.endswith("runs/pilot/README.md") for u in doc.links(src)))

    def test_a8_pilot_text_from_data(self):
        self.assertIn("36 / 40", self.built.text)
        self.assertIn("37 / 40", self.altered.text)
        self.assertNotIn("36 / 40", self.altered.text)
        self.assertIn("92.5%", self.altered.section_text("Pilot results (provisional)"))
        for doc, folder in ((self.built, PILOT), (self.committed, PILOT)):
            pilot = doc.section_text("Pilot results (provisional)")
            for text in ("Provisional", "40 tuning questions", "not statistically significant",
                         "not representative"):
                self.assertIn(text, pilot)
            p_value = json.loads((folder / "summary.json").read_text())["paired"]["mcnemar"]["p_value"]
            self.assertIn(f"{p_value:.3f}", pilot)
            self.check_misses(pilot, folder)
            for text in ("without the examples", "without few-shot", "without the few-shot"):
                self.assertNotIn(text, doc.text)
        with tempfile.TemporaryDirectory() as tmp:
            altered = self.altered.section_text("Pilot results (provisional)")
            self.check_misses(altered, altered_copy(Path(tmp)))
        pilot = self.built.section_text("Pilot results (provisional)")
        self.assertIn("Three quality bars were missed: answer quality, hard groups and safety.", pilot)
        with tempfile.TemporaryDirectory() as tmp:
            # The missed bars come from summary.json: mark safety as met and it drops out of the text.
            folder = Path(tmp) / "pilot"
            shutil.copytree(PILOT, folder)
            summary = json.loads((folder / "summary.json").read_text())
            for c in summary["criteria"]:
                if c.get("bar_key") == "confident_wrong_max":
                    c["met"] = True
            (folder / "summary.json").write_text(json.dumps(summary))
            text = Doc(build(Path(tmp), folder)).section_text("Pilot results (provisional)")
            self.assertIn("Two quality bars were missed: answer quality and hard groups.", text)
            self.assertNotIn("safety rate rests on", text)

    def check_misses(self, text: str, folder: Path):
        role = {criteria.REFERENCE: "reference", criteria.CANDIDATE: "candidate"}
        found = set(re.findall(rf"^({ID}) \((reference|candidate),", text, re.M))
        self.assertEqual(found, {(i, role[sid]) for sid, ids in failing(folder).items() for i in ids})

    def test_a9_hypotheses_identical(self):
        hyps = criteria.HYPOTHESES
        self.assertEqual(len(hyps), 2)
        self.assertTrue(hyps[0].startswith("H1 (the swap):"))
        self.assertTrue(hyps[1].startswith("H2 (the judge):"))
        for h in hyps:
            for bad in ("*", "`", "&", "‘", "’", "“", "”"):
                self.assertNotIn(bad, h)
        b = criteria.BARS
        derived = (f"{b['quality_max_drop'] * 100:.0f} points lower",
                   f"{b['slice_max_drop'] * 100:.0f} points",
                   f"{b['confident_wrong_max'] * 100:.0f}% of",
                   f"under {b['p95_latency_ms_max'] / 1000:.0f} seconds",
                   f"less than {b['stability_spread_max'] * 100:.0f} points",
                   f"at least {b['cost_cut_min'] * 100:.0f}% less",
                   f"at least {b['judge_kappa_min']}", f"under {b['judge_bias_max']}")
        self.assertEqual(derived, ("3 points lower", "10 points", "5% of", "under 2 seconds",
                                   "less than 3 points", "at least 40% less", "at least 0.6", "under 0.2"))
        joined = " ".join(hyps)
        for phrase in derived:
            self.assertIn(phrase, joined)
        self.assertEqual(criteria.BARS, PINNED_BARS)
        self.assertEqual(criteria.QUALITY_BARS, tuple(k for k in PINNED_BARS if k != "cost_cut_min"))
        self.assertEqual(criteria.MUST_MEASURE, ("quality_max_drop", "slice_max_drop", "confident_wrong_max"))
        self.assertEqual((criteria.CANDIDATE, criteria.REFERENCE),
                         ("gptoss20b-cautious-fewshot", "gptoss120b-default"))

        with mock.patch.object(sync_wiki, "slice_prs", return_value=[]):
            home = sync_wiki.build("o/r")["Home"]
        places = {name: (ROOT / name).read_text(encoding="utf-8")
                  for name in ("README.md", "DATASET.md", "docs/wiki/Home.md")}
        places.update({"generated Home": home, "placeholder build": self.built.text,
                       "committed docx": self.committed.text})
        for name, text in places.items():
            for h in hyps:
                self.assertIn(norm(h), norm(text), name)
            self.assertIn(FOLLOW_UP, norm(text), name)

    def test_a10_limits_framing(self):
        files = ["README.md", "DATASET.md", "report/layout.py", "report/README.md", "runs/pilot/README.md",
                 "docs/wiki/Home.md", "docs/wiki/Slice-14-Pilot-Report.md", "criteria.py"]
        texts = {f: (ROOT / f).read_text(encoding="utf-8") for f in files}
        texts["docx"] = self.committed.text
        texts["placeholder docx"] = self.built.text
        for name, text in texts.items():
            for sentence in re.split(r"[.!?]\s", text):
                if "free tier" in sentence.lower():
                    self.assertIsNone(MONEY.search(sentence), f"{name}: {sentence}")
        readme = texts["README.md"]
        for gone in ("14,400", "plan on two days"):
            self.assertNotIn(gone, readme)
        for text in ("100 requests", "8,000 tokens"):
            self.assertIn(text, readme)
        for doc in (self.built, self.committed):
            for title in ("Pilot results (provisional)", "What runs next"):
                self.assertIn("100 requests", doc.section_text(title), title)

    def test_a11_readme_pilot(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        summary_md = (PILOT / "summary.md").read_text(encoding="utf-8")
        start = readme.index("### Pilot (provisional")
        end = readme.find("\n## ", start)
        pilot = readme[start:end]
        numbers = re.findall(r"\d+\.\d%|\$\d+\.\d{4}", pilot)
        self.assertGreaterEqual(len(numbers), 8)
        for n in numbers:
            self.assertIn(n, summary_md)
        self.assertIn("runs/pilot/summary.md", pilot)
        for text in ("provisional", "not statistically significant", "200 test questions", "1 run"):
            self.assertIn(text, pilot)
        steps = readme[readme.index("### The study, step by step"):readme.index("### Single runs")]
        self.assertIn("--name main --split test --runs 1 --systems gptoss120b-default "
                      "gptoss20b-cautious-fewshot", steps)
        self.assertIn("later", steps)
        for text in ("40% or more", "week of engineering", "Prices change", "--prices", "merge commit",
                     "max tokens 256 (reasoning counts toward the limit",
                     "caps reasoning and the visible answer together", "2,046", "empty and cut-off answers",
                     "--keep-errors", "code **3**", "Re-run the same command"):
            self.assertIn(text, readme)

    def test_a12_plain_language(self):
        for doc in (self.built, self.committed):
            glossary = doc.section("Words used in this report")
            outside = "\n".join(p for i, p in enumerate(doc.paras) if i not in glossary)
            for word in ("Wilson", "CIs overlap", "ablation"):
                self.assertNotIn(word, outside)
            inside = doc.section_text("Words used in this report")
            for term in GLOSSARY:
                self.assertIn(term, inside)
            runs = run_texts(doc.xml)
            for text in SLICE_12_13_TEXT:
                self.assertTrue(any(text in r for r in runs), text)
            for text in ("the time 95 of every 100 calls beat",
                         "a paired test that only looks at the questions where the two systems disagree",
                         "after allowing for agreement by chance"):
                self.assertIn(text, outside)
        layout = (ROOT / "report/layout.py").read_text(encoding="utf-8")
        self.assertIn("(which covers the model's reasoning as well as its answer), no system prompt", layout)
        self.assertIn("fourteen", layout)
        total = re.search(r"(\d+) offline tests \(at the time of writing\)", self.committed.text)
        self.assertIsNotNone(total)
        self.assertNotIn("219 offline tests", self.committed.text)

    def test_a13_build_reproducible(self):
        with tempfile.TemporaryDirectory() as tmp:
            again = build(Path(tmp))
            self.assertEqual(again.read_bytes(), self.built_path.read_bytes())
        for name in FIGURES:
            self.assertIn(f"word/media/{name}.png", self.committed.names)
        self.assertIn("Pilot results (provisional)", [self.committed.paras[h] for h in self.committed.heads])
        self.assertIn('w:anchor="sec_05"', self.committed.xml)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            build_report.main(["--help"])
        self.assertIn("--pilot", out.getvalue())


class TestWikiAndLint(unittest.TestCase):
    def test_a14_wiki_and_home(self):
        wiki = ROOT / "docs" / "wiki"
        page = (wiki / "Slice-14-Pilot-Report.md").read_text(encoding="utf-8")
        for heading in ("## What changed", "## Acceptance criteria", "## Open points"):
            self.assertIn(heading, page)
        names = [n for cls in (TestPilotFiles, TestFigures, TestReport, TestWikiAndLint)
                 for n in vars(cls) if n.startswith("test_a")]
        self.assertEqual(len(names), 15)
        for name in names:
            self.assertIn(f"`{name}`", page)
        self.assertIn("|Slice-14-Pilot-Report]]", (wiki / "Home.md").read_text(encoding="utf-8"))
        self.assertTrue(sync_wiki.SLICE_PAGE.match("Slice-14-Pilot-Report.md"))

    def test_a15_no_unused_imports(self):
        files = ["report/charts.py", "report/layout.py", "report/build_report.py", "scripts/sync_wiki.py",
                 "criteria.py", "tests/test_pilot_report.py"]
        self.assertEqual([p for f in files for p in unused_imports(ROOT / f)], [])
        for n, line in enumerate((ROOT / "tests/test_pilot_report.py").read_text().splitlines(), 1):
            self.assertLessEqual(len(line), 110, n)


if __name__ == "__main__":
    unittest.main()
