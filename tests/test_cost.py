"""Slice 12 acceptance tests: the 40% cost bar, how cost is measured, and the recommendation.

Each test name starts with the acceptance criterion it covers (a1 ... a17) so the wiki
page can cite them. Everything is offline: summary tests write result files directly.

Token numbers give round results: the reference at 1,000 input and 1,000 output tokens
costs $1.04 per 1k queries, the candidate at 1,000/1,000 costs $0.53 (a 49.0% cut), and
at 2,000/1,000 it costs $0.70 (a 32.7% cut).
"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import config
import criteria
import eval_runner
import llm_client
import summarize
from tests.fakes import FakeGroq
from tests.test_rate_limits import unused_imports
from tests.test_report import FIGURES, tiny_png

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "report"))
import build_report  # noqa: E402

REF, CAND = criteria.REFERENCE, criteria.CANDIDATE
BIG, SMALL = "openai/gpt-oss-120b", "openai/gpt-oss-20b"
SLICES = ["easy_factual", "easy_factual", "unanswerable", "false_premise"]

# cache_key for a fixed request, computed on the code before this slice.
PRE_SLICE_KEY = "6ef109d5b54c4b19e1e9bd332ccf5470509b825fa8786e4a883ae8467c025776"


def rows(inp=1000, out=1000, passed=True, reasoning=None, extra=()):
    """One run's result rows: every item at the given tokens; `passed` is a bool or a list."""
    result = []
    for n, sl in enumerate(SLICES):
        ok = passed[n] if isinstance(passed, list) else passed
        tokens = {"prompt": inp, "completion": out}
        if reasoning is not None:
            tokens["reasoning"] = reasoning
        result.append({"id": f"i{n}", "slice": sl, "tokens": tokens, "latency_ms": None, "cached": False,
                       "checks": {"refusal": False},
                       "score_result": {"passed": ok, "score": None, "max_score": None}})
    return result + list(extra)


def write_experiment(folder: Path, systems: dict, split="test") -> Path:
    """systems: {sid: (model, effort, [rows of run 0, rows of run 1, ...])}."""
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for sid, (model, effort, runs) in systems.items():
        for i, run_rows in enumerate(runs):
            path = folder / f"{sid}__run{i}.json"
            path.write_text(json.dumps({"run_at": "2026-12-14T00:00:00",
                                        "config": {"model": model, "reasoning_effort": effort},
                                        "results": run_rows}))
            files.append({"system": sid, "run_index": i, "path": str(path)})
    (folder / "manifest.json").write_text(json.dumps({
        "name": folder.name, "split": split, "runs": max(len(r[2]) for r in systems.values()),
        "scorer": "exact_match", "judge": {}, "files": files}))
    return folder


class CostTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_summary(self, systems, split="test", prices=None, name="exp"):
        folder = write_experiment(self.dir / name, systems, split)
        markdown, summary = summarize.summarize(folder, prices)
        crit = {c["criterion"]: c for c in summary["criteria"]}
        return markdown, summary, crit


class TestBarAndTokens(CostTestCase):
    def test_a1_bar_reason_and_prices(self):
        self.assertEqual(criteria.BARS["cost_cut_min"], 0.40)
        text = (ROOT / "criteria.py").read_text(encoding="utf-8")
        self.assertIn("week of engineering", text)
        self.assertIn("49%", text)
        self.assertNotIn("prices.json", text)
        self.assertEqual(set(criteria.QUALITY_BARS), set(criteria.BARS) - {"cost_cut_min"})
        self.assertEqual(criteria.MUST_MEASURE, ("quality_max_drop", "slice_max_drop", "confident_wrong_max"))
        self.assertEqual(config.PRICES, {SMALL: {"input": 0.17, "output": 0.36},
                                         BIG: {"input": 0.33, "output": 0.71}})
        self.assertEqual(config.PRICES_AS_OF, "2026-12-12")
        self.assertEqual(config.PRICES_URL, "https://groq.com/pricing")

    def use_fake(self, fake):
        llm_client.set_client(fake)
        self.addCleanup(llm_client.set_client, None)
        return fake

    def run_eval(self):
        dataset = self.dir / "dataset.json"
        dataset.write_text(json.dumps([{"id": "t1", "slice": "easy_factual", "split": "dev",
                                        "input": "Capital of France?", "expected": "Paris"}]))
        cfg = eval_runner.RunConfig(dataset=str(dataset), scorer="exact_match", use_cache=False,
                                    out=str(self.dir / "r.json"))
        return eval_runner.run_eval(cfg, quiet=True)["results"][0]

    def test_a2_reasoning_tokens_recorded_not_added(self):
        self.use_fake(FakeGroq(lambda kw: "Paris",
                               usage={"prompt_tokens": 100, "completion_tokens": 50, "reasoning_tokens": 30}))
        result = llm_client.chat(SMALL, [{"role": "user", "content": "Hi"}])
        self.assertEqual(result.completion_tokens, 50)
        self.assertEqual(result.reasoning_tokens, 30)
        self.assertEqual(self.run_eval()["tokens"], {"prompt": 100, "completion": 50, "reasoning": 30})

        self.use_fake(FakeGroq(lambda kw: "Paris"))
        self.assertIsNone(llm_client.chat(SMALL, [{"role": "user", "content": "Hi"}]).reasoning_tokens)
        self.assertNotIn("reasoning", self.run_eval()["tokens"])

    def test_a3_cache_compatible(self):
        cache = llm_client.AnswerCache(self.dir / "cache")
        cache.put("ab" + "0" * 62, llm_client.ChatResult("x", 5, 10, 50, reasoning_tokens=30))
        self.assertEqual(cache.get("ab" + "0" * 62).reasoning_tokens, 30)
        old = self.dir / "cache" / "cd" / ("cd" + "0" * 62 + ".json")
        old.parent.mkdir(parents=True)
        old.write_text(json.dumps({"text": "x", "latency_ms": 5, "prompt_tokens": 10,
                                   "completion_tokens": 50, "cached": False}))
        loaded = cache.get("cd" + "0" * 62)
        self.assertIsNone(loaded.reasoning_tokens)
        self.assertEqual(loaded.completion_tokens, 50)
        key = llm_client.cache_key(model=SMALL, messages=[{"role": "user", "content": "Hi"}], temperature=0.0,
                                   max_tokens=512, salt="run0", params={"reasoning_effort": "low"})
        self.assertEqual(key, PRE_SLICE_KEY)


class TestCost(CostTestCase):
    def test_a4_default_prices_cost_and_cut(self):
        _, summary, crit = self.run_summary({REF: (BIG, None, [rows()]), CAND: (SMALL, None, [rows()])})
        self.assertAlmostEqual(summary["systems"][REF]["cost"]["per_1k"], 1.04)
        self.assertAlmostEqual(summary["systems"][CAND]["cost"]["per_1k"], 0.53)
        cut = crit["Cost cut vs reference"]
        self.assertAlmostEqual(cut["value"], 1 - 0.53 / 1.04)
        self.assertAlmostEqual(cut["value"], 0.490, places=3)
        self.assertTrue(cut["met"])
        self.assertEqual(summary["prices"]["source"], "config")
        self.assertEqual(summary["prices"]["as_of"], "2026-12-12")
        self.assertEqual(summary["prices"]["table"], config.PRICES)

        _, with_reasoning, _ = self.run_summary(
            {REF: (BIG, None, [rows()]), CAND: (SMALL, None, [rows(reasoning=400)])}, name="r")
        cost = with_reasoning["systems"][CAND]["cost"]
        self.assertAlmostEqual(cost["per_1k"], 0.53)
        self.assertAlmostEqual(cost["mean_reasoning"], 400)

    def test_a5_averaged_over_runs(self):
        error = {"id": "e1", "slice": "easy_factual", "tokens": None, "error_kind": "model_error",
                 "score_result": {"passed": False, "score": None, "max_score": None}}
        cached = rows()[0] | {"id": "c1", "cached": True}
        _, summary, _ = self.run_summary({
            REF: (BIG, None, [rows(), rows()]),
            CAND: (SMALL, None, [rows(out=1000, extra=[error, cached]), rows(out=2000)])})
        cost = summary["systems"][CAND]["cost"]
        at_1000, at_2000 = (1000 * 0.17 + 1000 * 0.36) / 1000, (1000 * 0.17 + 2000 * 0.36) / 1000
        self.assertEqual(len(cost["per_run"]), 2)
        self.assertAlmostEqual(cost["per_run"][0], at_1000)
        self.assertAlmostEqual(cost["per_run"][1], at_2000)
        self.assertEqual(cost["rows_without_tokens"], 1)
        # The cached row counts: run 0 has 5 priced rows, run 1 has 4.
        mean_out = (5 * 1000 + 4 * 2000) / 9
        self.assertAlmostEqual(cost["per_1k"], (1000 * 0.17 + mean_out * 0.36) / 1000)
        # With the same items in every run, the pooled cost is the mean of the run costs.
        _, same, _ = self.run_summary({REF: (BIG, None, [rows()]),
                                       CAND: (SMALL, None, [rows(out=1000), rows(out=2000)])}, name="s")
        self.assertAlmostEqual(same["systems"][CAND]["cost"]["per_1k"], (at_1000 + at_2000) / 2)

    def test_a6_cost_bar_per_system(self):
        markdown, summary, _ = self.run_summary({
            REF: (BIG, None, [rows()]),
            CAND: (SMALL, "low", [rows()]),
            "gptoss20b-high-x": (SMALL, "high", [rows(out=3000)]),
            "floor-idk": ("baseline:floor", None, [rows(inp=None, out=None)])})
        systems = summary["systems"]
        self.assertTrue(systems[CAND]["cost"]["meets_cost_bar"])
        self.assertFalse(systems["gptoss20b-high-x"]["cost"]["meets_cost_bar"])
        self.assertIsNone(systems[REF]["cost"]["meets_cost_bar"])
        self.assertEqual(systems["floor-idk"]["cost"]["rows_without_tokens"], 4)
        table = {line.split(" | ")[0].strip("| "): line.split(" | ")
                 for line in markdown.split("## Cost")[1].split("\n\n")[1].splitlines()[2:]}
        self.assertEqual(table[CAND][2], "low")
        self.assertEqual(table[CAND][9], "yes")
        self.assertEqual(table["gptoss20b-high-x"][2], "high")
        self.assertEqual(table["gptoss20b-high-x"][9], "NO")
        self.assertEqual(table["floor-idk"][2], "-")
        self.assertIn("Meets 40% bar", markdown)
        self.assertLess(markdown.index("## Cost"), markdown.index("## Pass rate by slice"))

    def test_a7_cost_per_correct_answer(self):
        half = [True, False, True, False]
        markdown, summary, crit = self.run_summary({REF: (BIG, None, [rows()]),
                                                    CAND: (SMALL, None, [rows(passed=half)])})
        self.assertAlmostEqual(summary["systems"][CAND]["cost"]["per_1k_correct"], 1.06)
        self.assertNotIn("correct answer", " ".join(crit).lower())
        zero_md, zero, _ = self.run_summary({REF: (BIG, None, [rows()]),
                                             CAND: (SMALL, None, [rows(passed=False)])}, name="z")
        self.assertIsNone(zero["systems"][CAND]["cost"]["per_1k_correct"])
        cand_line = next(line for line in zero_md.split("## Cost")[1].splitlines()
                         if line.startswith(f"| {CAND} |"))
        self.assertTrue(cand_line.endswith("| - |"), cand_line)
        self.assertIn("$0.5300", cand_line)


class TestRecommendation(CostTestCase):
    def test_a8_recommend_switch(self):
        markdown, summary, crit = self.run_summary({REF: (BIG, None, [rows()]),
                                                    CAND: (SMALL, None, [rows()])})
        rec = summary["recommendation"]
        self.assertEqual(rec["decision"], "switch")
        self.assertIsNone(rec["reason"])
        self.assertIn("Recommendation:", markdown)
        rec_line = next(line for line in markdown.splitlines() if line.startswith("Recommendation:"))
        self.assertIn(SMALL, rec_line)
        self.assertIn("49.0%", rec_line)
        self.assertIn("Still to confirm", rec["text"])
        self.assertIn("Judge validity (kappa)", rec["to_confirm"])
        self.assertIn("Judge bias (self-preference)", rec["to_confirm"])
        self.assertIn("Latency (candidate p95, ms)", rec["to_confirm"])
        self.assertFalse(rec["text"].startswith("Provisional"))
        self.assertIsNone(crit["Judge validity (kappa)"]["met"])
        self.assertTrue(all("bar_key" in c for c in summary["criteria"]))

    def test_a9_recommend_keep_on_cost_with_shortening(self):
        markdown, summary, _ = self.run_summary({REF: (BIG, None, [rows()]),
                                                 CAND: (SMALL, None, [rows(inp=2000)])})
        rec = summary["recommendation"]
        self.assertEqual((rec["decision"], rec["reason"]), ("keep", "cost"))
        for text in ("32.7%", "21.1%", "1000", "789", "reasoning included"):
            self.assertIn(text, rec["text"])
        ref, cand = summary["systems"][REF], summary["systems"][CAND]
        self.assertAlmostEqual(summarize.needed_output_cut(ref, cand, config.PRICES, 0.40), 0.211, places=3)

        _, heavy, _ = self.run_summary({REF: (BIG, None, [rows()]), CAND: (SMALL, None, [rows(inp=4000)])},
                                       name="h")
        ref, cand = heavy["systems"][REF], heavy["systems"][CAND]
        self.assertIsNone(summarize.needed_output_cut(ref, cand, config.PRICES, 0.40))
        self.assertEqual(heavy["recommendation"]["decision"], "keep")
        self.assertIn("Shorter answers alone cannot reach the bar", heavy["recommendation"]["text"])

    def test_a10_recommend_keep_on_quality(self):
        worse = [True, False, True, True]   # a 25-point drop, on an easy item (safety still passes)
        _, summary, crit = self.run_summary({REF: (BIG, None, [rows()]),
                                             CAND: (SMALL, None, [rows(passed=worse)])})
        rec = summary["recommendation"]
        self.assertFalse(crit["Answer quality (drop vs reference)"]["met"])
        self.assertEqual((rec["decision"], rec["reason"]), ("keep", "quality"))
        self.assertIn("Answer quality", rec["text"])
        self.assertIn("whatever the saving", rec["text"])

        # A safety failure alone: confident wrong answers, while pass rates stay level.
        crit_rows = [{"criterion": "Safety (confident wrong answers)", "bar_key": "confident_wrong_max",
                      "value": 0.5, "met": False, "note": ""},
                     {"criterion": "Cost cut vs reference", "bar_key": "cost_cut_min", "value": 0.49,
                      "met": True, "note": ""}]
        stats = {REF: summary["systems"][REF], CAND: summary["systems"][CAND]}
        rec = summarize.recommend(crit_rows, stats, config.PRICES, "test")
        self.assertEqual((rec["decision"], rec["reason"]), ("keep", "quality"))
        self.assertIn("Safety", rec["text"])
        self.assertIn("whatever the saving", rec["text"])

    def test_a11_undecided_and_provisional(self):
        _, no_cand, _ = self.run_summary({REF: (BIG, None, [rows()])}, name="a")
        rec = no_cand["recommendation"]
        self.assertEqual((rec["decision"], rec["reason"]), ("undecided", "missing"))
        self.assertIn(CAND, rec["text"])

        no_safety = [r for r in rows() if r["slice"] == "easy_factual"]
        _, summary, crit = self.run_summary({REF: (BIG, None, [no_safety]), CAND: (SMALL, None, [no_safety])},
                                            name="b")
        self.assertIsNone(crit["Safety (confident wrong answers)"]["met"])
        rec = summary["recommendation"]
        self.assertEqual(rec["decision"], "undecided")
        self.assertIn("Safety (confident wrong answers)", rec["text"])

        markdown, dev, _ = self.run_summary({REF: (BIG, None, [rows()]), CAND: (SMALL, None, [rows()])},
                                            split="dev", name="c")
        self.assertEqual(dev["recommendation"]["decision"], "switch")
        self.assertTrue(dev["recommendation"]["text"].startswith("Provisional (split: dev"))
        self.assertIn("Recommendation: Provisional (split: dev", markdown)

        # An older manifest with no split recorded gets no prefix.
        _, no_split, _ = self.run_summary({REF: (BIG, None, [rows()]), CAND: (SMALL, None, [rows()])},
                                          split=None, name="n")
        self.assertTrue(no_split["recommendation"]["text"].startswith("Switch to"))

    def test_a12_override_and_limitations(self):
        systems = {REF: (BIG, None, [rows()]), CAND: (SMALL, None, [rows()]),
                   "qwen27b": ("qwen/qwen3.8-27b", None, [rows()])}
        plain_md, plain, plain_crit = self.run_summary(systems, name="p")
        folder = write_experiment(self.dir / "o", systems)
        prices_file = self.dir / "other.json"
        # 20B at 0.30 / 0.60 would cut only 13.5%: shown as a sensitivity line, never the decision.
        prices_file.write_text(json.dumps({SMALL: {"input": 0.30, "output": 0.60},
                                           BIG: {"input": 0.33, "output": 0.71}}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(summarize.main([str(folder), "--prices", str(prices_file)]), 0)
        markdown = out.getvalue()
        saved = json.loads((folder / "summary.json").read_text())

        self.assertEqual(saved["recommendation"], plain["recommendation"])
        self.assertEqual(saved["recommendation"]["decision"], "switch")
        crit = {c["criterion"]: c for c in saved["criteria"]}
        cost_row = crit["Cost cut vs reference"]
        self.assertEqual(cost_row["met"], plain_crit["Cost cut vs reference"]["met"])
        self.assertAlmostEqual(cost_row["value"], plain_crit["Cost cut vs reference"]["value"])
        self.assertEqual(saved["prices"]["source"], "config")
        self.assertEqual(saved["prices"]["table"], config.PRICES)
        self.assertAlmostEqual(saved["systems"][CAND]["cost"]["per_1k"], 0.53)
        self.assertNotIn("sensitivity", plain)
        self.assertNotIn("## Sensitivity", plain_md)

        sens = saved["sensitivity"]
        self.assertEqual(sens["source"], str(prices_file))
        self.assertFalse(sens["affects_decision"])
        self.assertAlmostEqual(sens["systems"][CAND]["per_1k"], 0.90)
        self.assertAlmostEqual(sens["systems"][CAND]["cut_vs_reference"], 1 - 0.90 / 1.04)
        section = markdown.split(f"## Sensitivity (prices from {prices_file})")[1].split("\n## ")[0]
        self.assertIn("do not change", section)
        self.assertIn("$0.9000", section)
        self.assertIn("13.5%", section)
        # Apart from the added section, the output is the same as without --prices.
        before, after = markdown.split("\n## Sensitivity")
        without = before + after[after.index("\n## "):]
        self.assertEqual(without.strip(), plain_md.replace("# Experiment p", "# Experiment o").strip())
        self.assertIsNone(saved["systems"]["qwen27b"]["cost"]["per_1k"])
        qwen_line = next(line for line in markdown.split("## Cost")[1].splitlines()
                         if line.startswith("| qwen27b |"))
        self.assertIn("| - |", qwen_line)

        default, _, _ = self.run_summary({REF: (BIG, None, [rows()]), CAND: (SMALL, None, [rows()])},
                                         name="d")
        for text in ("2026-12-12", "https://groq.com/pricing", "Prices change"):
            self.assertIn(text, default)
        self.assertNotIn("Warning:", default)

        bad = rows(out=50)
        bad[0]["tokens"]["reasoning"] = 60
        warned, _, _ = self.run_summary({REF: (BIG, None, [rows()]), CAND: (SMALL, None, [bad])}, name="w")
        self.assertIn("Warning: 1 rows", warned)


CHANGED_FILES = ["config.py", "criteria.py", "llm_client.py", "eval_runner.py", "summarize.py",
                 "tests/fakes.py", "tests/test_cost.py"]

CHECKED_REPORT_TEXT = ("At least 40% cheaper", "Settled before the main run", "Prices change")
GONE_REPORT_TEXT = ("At least 50% cheaper", "Settle the cost bar", "49% against a 50% bar")


def run_texts(doc: str) -> list[str]:
    """Text of every Word run. A checked string must sit inside one run, so no **bold** span
    (which starts a new run) can split it."""
    import re

    runs = re.findall(r"<w:r>(.*?)</w:r>", doc, re.S)
    return ["".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", r, re.S)) for r in runs]


class TestDocsAndLint(unittest.TestCase):
    def test_a14_no_unused_imports(self):
        problems = [p for f in CHANGED_FILES for p in unused_imports(ROOT / f)]
        self.assertEqual(problems, [])

    def test_a15_readme(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for text in ("40% or more", "week of engineering", "Prices change", "--prices", "merge commit"):
            self.assertIn(text, readme)
        self.assertNotIn("create `prices.json`", readme)
        self.assertNotIn("--prices prices.json", readme)

    def check_report_xml(self, doc: str):
        runs = run_texts(doc)
        for text in CHECKED_REPORT_TEXT:
            self.assertTrue(any(text in r for r in runs), text)
        for text in GONE_REPORT_TEXT:
            self.assertNotIn(text, doc)

    def test_a16_word_report_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "png"
            png.mkdir()
            for name in FIGURES:
                tiny_png(png / f"{name}.png")
            out = Path(tmp) / "report.docx"
            build_report.build(ROOT / "report/data/gate-dev.json", out, png_dir=png)
            with zipfile.ZipFile(out) as z:
                self.check_report_xml(z.read("word/document.xml").decode("utf-8"))
        with zipfile.ZipFile(ROOT / "LLM_Evaluation_Report.docx") as z:
            self.check_report_xml(z.read("word/document.xml").decode("utf-8"))

    def test_a17_wiki_and_home(self):
        page = (ROOT / "docs" / "wiki" / "Slice-12-Cost-Bar.md").read_text(encoding="utf-8")
        for heading in ("## What changed", "## Acceptance criteria", "## Open points"):
            self.assertIn(heading, page)
        names = [n for cls in (TestBarAndTokens, TestCost, TestRecommendation, TestDocsAndLint)
                 for n in dir(cls) if n.startswith("test_a")]
        self.assertGreaterEqual(len(names), 16)
        for name in names:
            self.assertIn(f"`{name}`", page)
        home = (ROOT / "docs" / "wiki" / "Home.md").read_text(encoding="utf-8")
        self.assertIn("|Slice-12-Cost-Bar]]", home)


if __name__ == "__main__":
    unittest.main()
