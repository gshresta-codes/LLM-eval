"""Slice 13 acceptance tests: empty answers, the token limit, and the max-tokens ablation.

Each test name starts with the acceptance criterion it covers (a1 ... a14) so the wiki
page can cite them. Everything is offline: client tests use FakeGroq, summary tests write
result files directly with the helpers from tests/test_cost.py.
"""

import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import ci_gate
import criteria
import eval_runner
import llm_client
import metrics
import summarize
import systems
from tests.fakes import FakeGroq
from tests.test_ci_gate import GateTestCase, sensible_judge
from tests.test_cost import PRE_SLICE_KEY, rows, run_texts, write_experiment
from tests.test_rate_limits import unused_imports
from tests.test_report import FIGURES, tiny_png

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "report"))
import build_report  # noqa: E402

REF, CAND = criteria.REFERENCE, criteria.CANDIDATE
BIG, SMALL = "openai/gpt-oss-120b", "openai/gpt-oss-20b"

# SHA-256 of criteria.py: no bar may change. Slice 14 changed the docstring and added HYPOTHESES
# only; the bars themselves are pinned in tests/test_pilot_report.py.
CRITERIA_SHA256 = "7a6f348f9d97a13d5c5f50b3b4e8f9fc37476ff49ea56f0d51e66cbd66df1ce5"


def answered(actuals, passed=True, finish=None):
    """rows() from test_cost with chosen answers; `finish` is a list of finish_reason or None."""
    result = rows(passed=passed)
    for n, r in enumerate(result):
        r["actual"] = actuals[n]
        if finish is not None and finish[n] is not None:
            r["finish_reason"] = finish[n]
    return result


def set_max_tokens(folder: Path, sid: str, value: int) -> None:
    """Add max_tokens to the run config of every result file of one system."""
    for path in folder.glob(f"{sid}__run*.json"):
        data = json.loads(path.read_text())
        data["config"]["max_tokens"] = value
        path.write_text(json.dumps(data))


class EmptyTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def use_fake(self, fake):
        llm_client.set_client(fake)
        self.addCleanup(llm_client.set_client, None)
        return fake

    def experiment(self, systems_, max_tokens=None, name="exp"):
        folder = write_experiment(self.dir / name, systems_)
        for sid, value in (max_tokens or {}).items():
            set_max_tokens(folder, sid, value)
        return folder


class TestCapture(EmptyTestCase):
    def run_eval(self, quiet=True):
        dataset = self.dir / "dataset.json"
        dataset.write_text(json.dumps([{"id": "t1", "slice": "easy_factual", "split": "dev",
                                        "input": "Capital of France?", "expected": "Paris"}]))
        cfg = eval_runner.RunConfig(dataset=str(dataset), scorer="exact_match", use_cache=False,
                                    out=str(self.dir / "r.json"))
        return eval_runner.run_eval(cfg, quiet=quiet)["results"][0]

    def test_a1_finish_reason_captured(self):
        msgs = [{"role": "user", "content": "Hi"}]
        self.use_fake(FakeGroq(lambda kw: "", finish_reason="length"))
        result = llm_client.chat(SMALL, msgs)
        self.assertEqual(result.text, "")
        self.assertEqual(result.finish_reason, "length")
        self.use_fake(FakeGroq(lambda kw: "<think>still thinking", finish_reason="length"))
        self.assertEqual(llm_client.chat(SMALL, msgs).text, "")
        self.use_fake(FakeGroq(lambda kw: "Paris"))
        self.assertIsNone(llm_client.chat(SMALL, msgs).finish_reason)

    def test_a2_row_field_and_log(self):
        self.use_fake(FakeGroq(lambda kw: "", finish_reason="length"))
        row = self.run_eval()
        self.assertEqual(row["finish_reason"], "length")
        self.assertEqual(row["actual"], "")

        self.use_fake(FakeGroq(lambda kw: "Paris"))
        row = self.run_eval()
        self.assertNotIn("finish_reason", row)
        self.assertEqual(row["tokens"], {"prompt": 10, "completion": 5})

        self.use_fake(FakeGroq(lambda kw: "", finish_reason="length"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.run_eval(quiet=False)
        self.assertIn("! Empty answer (finish_reason: length)", out.getvalue())

    def test_a3_cache_compatible(self):
        cache = llm_client.AnswerCache(self.dir / "cache")
        cache.put("ab" + "0" * 62, llm_client.ChatResult("", 5, 10, 50, finish_reason="length"))
        self.assertEqual(cache.get("ab" + "0" * 62).finish_reason, "length")
        old = {"text": "x", "latency_ms": 5, "prompt_tokens": 10, "completion_tokens": 50, "cached": False}
        for key, data in (("cd" + "0" * 62, {**old, "reasoning_tokens": 30}), ("ef" + "0" * 62, old)):
            path = self.dir / "cache" / key[:2] / f"{key}.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(data))
            loaded = cache.get(key)
            self.assertIsNone(loaded.finish_reason)
            self.assertEqual(loaded.completion_tokens, 50)
        key = llm_client.cache_key(model=SMALL, messages=[{"role": "user", "content": "Hi"}], temperature=0.0,
                                   max_tokens=512, salt="run0", params={"reasoning_effort": "low"})
        self.assertEqual(key, PRE_SLICE_KEY)


class TestHelpers(EmptyTestCase):
    def test_a4_row_helpers(self):
        self.assertTrue(metrics.is_empty_answer({"actual": ""}))
        self.assertTrue(metrics.is_empty_answer({"actual": "  \n"}))
        self.assertFalse(metrics.is_empty_answer({"actual": "Paris"}))
        self.assertFalse(metrics.is_empty_answer({"actual": None}))
        self.assertFalse(metrics.is_empty_answer({"actual": "", "error_kind": "model_error"}))

        sample = [
            {"slice": "code_explanation", "actual": None, "error_kind": "model_error"},
            {"slice": "code_explanation", "actual": ""},
            {"slice": "code_explanation", "actual": "", "finish_reason": "length"},
            {"slice": "multi_step", "actual": "Half an answer", "finish_reason": "length"},
            {"slice": "multi_step", "actual": "A full answer"},
        ]
        self.assertEqual(metrics.answer_health(sample), {
            "answered": 4, "empty": 2, "finish_reason_rows": 2, "hit_token_limit": 2,
            "empty_by_slice": {"code_explanation": 2}})
        no_reason = [{"slice": "x", "actual": ""}, {"slice": "x", "actual": "y"}]
        self.assertIsNone(metrics.answer_health(no_reason)["hit_token_limit"])


class TestSummary(EmptyTestCase):
    def ablation_experiment(self, name="exp"):
        empty1 = answered(["", "a", "b", "c"], passed=[False, True, True, True],
                          finish=["length", "stop", "stop", "stop"])
        empty2 = answered(["", "", "b", "c"], passed=[False, False, True, True],
                          finish=["length", "length", "stop", "stop"])
        return self.experiment({
            REF: (BIG, "low", [answered(["a", "b", "c", "d"])]),
            "abl-max256": (BIG, "low", [empty1, empty2]),
        }, max_tokens={REF: 1024, "abl-max256": 256}, name=name)

    def test_a5_summary_section(self):
        markdown, summary = summarize.summarize(self.ablation_experiment())
        answers = summary["systems"]["abl-max256"]["answers"]
        self.assertEqual(answers["empty"], 3)
        self.assertEqual(answers["max_tokens"], 256)
        self.assertEqual(answers["answered"], 8)
        self.assertEqual(answers["hit_token_limit"], 3)
        self.assertIn("## Empty and cut-off answers", markdown)
        self.assertIn("| System | Max tokens | Effort | Answers | Empty | Hit token limit | Empty by slice |",
                      markdown)
        self.assertLess(markdown.index("## Cost"), markdown.index("## Empty and cut-off answers"))
        self.assertLess(markdown.index("## Empty and cut-off answers"),
                        markdown.index("## Pass rate by slice"))
        self.assertIn("| abl-max256 | 256 | low | 8 | 3 | 3 | easy_factual 3 |", markdown)
        # The reference's rows carry no finish_reason, so "Hit token limit" shows "-".
        self.assertIn(f"| {REF} | 1024 | low | 4 | 0 | - | - |", markdown)
        self.assertIn("max_tokens covers reasoning and the answer together", markdown)

    def test_a6_warning_and_summary_json(self):
        folder = self.ablation_experiment()
        markdown, summary = summarize.summarize(folder)
        lines = markdown.splitlines()
        split = next(i for i, line in enumerate(lines) if line.startswith("Split:"))
        self.assertEqual(lines[split + 1], "")  # the warning is its own paragraph
        warning = lines[split + 2]
        self.assertTrue(warning.startswith(
            "Warning: empty answers in 1 system(s): abl-max256 (max_tokens 256): 3 of"), warning)
        self.assertEqual(warning, 'Warning: empty answers in 1 system(s): abl-max256 (max_tokens 256): '
                                  '3 of 8. See "Empty and cut-off answers".')
        self.assertEqual(summary["empty_answers"],
                         {"total": 3, "systems": {"abl-max256": 3}, "warning": warning})
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            summarize.main([str(folder)])
        self.assertIn(warning, err.getvalue())

        healthy = self.experiment({REF: (BIG, "low", [answered(["a", "b", "c", "d"])])},
                                  max_tokens={REF: 1024}, name="healthy")
        markdown, summary = summarize.summarize(healthy)
        self.assertNotIn("Warning: empty answers", markdown)
        self.assertIsNone(summary["empty_answers"]["warning"])
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            summarize.main([str(healthy)])
        self.assertEqual(err.getvalue(), "")

    def test_a7_errors_and_baselines(self):
        with_error = answered(["a", "b", "c", "d"])
        with_error[0].update(actual=None, tokens=None, error_kind="model_error")
        folder = self.experiment({
            REF: (BIG, "low", [with_error]),
            "floor-idk": ("baseline:floor", None, [answered(["I don't know."] * 4, passed=False)]),
            "shuffled": ("baseline:shuffled", None, [answered(["", "b", "c", "d"], passed=False)]),
        }, max_tokens={REF: 1024, "floor-idk": 1024, "shuffled": 1024})
        markdown, summary = summarize.summarize(folder)
        ref = summary["systems"][REF]["answers"]
        self.assertEqual((ref["answered"], ref["empty"]), (3, 0))
        self.assertEqual(summary["systems"]["floor-idk"]["answers"]["empty"], 0)
        shuffled = summary["systems"]["shuffled"]["answers"]
        self.assertEqual(shuffled["empty"], 1)
        self.assertIsNone(shuffled["max_tokens"])
        self.assertIn("| shuffled | - | - | 4 | 1 | - | easy_factual 1 |", markdown)
        self.assertIn("Warning: empty answers in 1 system(s): shuffled: 1 of 4.", markdown)

    def test_a8_no_bar_changes(self):
        digest = hashlib.sha256((ROOT / "criteria.py").read_bytes()).hexdigest()
        self.assertEqual(digest, CRITERIA_SHA256)

        def run(fail_text, name):
            cand = answered([fail_text, fail_text, "c", "d"], passed=[False, False, True, True])
            folder = self.experiment({
                REF: (BIG, "low", [answered(["a", "b", "c", "d"])]),
                CAND: (SMALL, "low", [cand]),
            }, max_tokens={REF: 1024, CAND: 1024}, name=name)
            return summarize.summarize(folder)[1]

        blank, wrong = run("", "blank"), run("Wrong.", "wrong")
        self.assertEqual(blank["empty_answers"]["total"], 2)
        self.assertEqual(wrong["empty_answers"]["total"], 0)
        self.assertEqual(blank["criteria"], wrong["criteria"])
        self.assertEqual(blank["recommendation"], wrong["recommendation"])


def empty_easy1(kw):
    """The gate's model returns a blank answer for 'Easy 1?'; everything else is sensible."""
    if kw["messages"][-1]["content"] == "Easy 1?":
        return ""
    return sensible_judge(kw)


def no_idea_easy1(kw):
    if kw["messages"][-1]["content"] == "Easy 1?":
        return "No idea."
    return sensible_judge(kw)


def length_for_easy1(kw):
    return "length" if kw["messages"][-1]["content"] == "Easy 1?" else None


class TestGate(GateTestCase):
    def use(self, fake):
        llm_client.set_client(fake)
        self.addCleanup(llm_client.set_client, None)

    def argv(self, *extra):
        return ["--dataset", str(self.d / "dataset.json"), "--canaries", str(self.d / "canaries.json"),
                "--baseline", str(self.d / "baseline.json"), "--out-dir", str(self.d / "out"),
                "--no-cache", "--summary", "", *extra]

    def test_a9_ci_gate_warns_only(self):
        self.use(FakeGroq(empty_easy1, finish_reason=length_for_easy1))
        code, report = ci_gate.run_gate(self.args("--skip-canaries"))
        self.assertEqual(code, 0)
        self.assertEqual(report["answers"]["empty"], 1)
        lines = ci_gate.render(report).splitlines()
        verdict = next(i for i, line in enumerate(lines) if line.startswith("**PASSED**"))
        self.assertEqual(lines[verdict + 1], "")  # the warning is its own paragraph
        self.assertTrue(lines[verdict + 2].startswith(
            "Warning: 1 of 8 answers came back empty (1 hit the token limit)"), lines[verdict + 2])
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "test"}), contextlib.redirect_stdout(out):
            self.assertEqual(ci_gate.main(self.argv("--skip-canaries")), 0)
        self.assertIn("::warning::Warning: 1 of 8 answers came back empty", out.getvalue())

        # With a baseline, the empty answer fails exactly like a wrong one; the warning changes nothing.
        self.use(FakeGroq(sensible_judge))
        code, healthy = ci_gate.run_gate(self.args("--skip-canaries", "--update-baseline"))
        self.assertNotIn("Warning:", ci_gate.render(healthy))
        self.use(FakeGroq(empty_easy1, finish_reason=length_for_easy1))
        code_empty, empty = ci_gate.run_gate(self.args("--skip-canaries"))
        self.use(FakeGroq(no_idea_easy1))
        code_wrong, wrong = ci_gate.run_gate(self.args("--skip-canaries"))
        self.assertEqual(code_empty, code_wrong)
        self.assertEqual(empty["failures"], wrong["failures"])
        self.assertEqual(empty["ok"], wrong["ok"])
        self.assertIn("Warning:", ci_gate.render(empty))
        self.assertNotIn("Warning:", ci_gate.render(wrong))


class TestAblationAndDocs(unittest.TestCase):
    def test_a10_ablation_description(self):
        abl = systems.get_system("abl-max256")
        self.assertIn("reasoning included", abl.role)
        self.assertIn("empties the answer", abl.role)
        self.assertEqual(abl.overrides, {"max_tokens": 256})
        self.assertEqual(abl.model, "openai/gpt-oss-120b")

    def test_a11_readme_and_layout(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for text in ("max tokens 256 (reasoning counts toward the limit",
                     "caps reasoning and the visible answer together", "2,046", "empty and cut-off answers"):
            self.assertIn(text, readme)
        layout = (ROOT / "report" / "layout.py").read_text(encoding="utf-8")
        self.assertIn("(which covers the model's reasoning as well as its answer), no system prompt", layout)
        self.assertIn("fourteen", layout)
        self.assertNotIn("a shorter answer limit", layout)

    def check_report_xml(self, doc: str):
        runs = run_texts(doc)
        for text in ("covers hidden reasoning as well as the answer", "fourteen small, reviewed steps",
                     "a tight token limit (which covers the model's reasoning as well as its answer), "):
            self.assertTrue(any(text in r for r in runs), text)
        for text in ("a shorter answer limit", "thirteen small"):
            self.assertNotIn(text, doc)

    def test_a12_word_report_text(self):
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

    def test_a13_wiki_and_home(self):
        wiki = ROOT / "docs" / "wiki"
        page = (wiki / "Slice-13-Empty-Answers.md").read_text(encoding="utf-8")
        for heading in ("## What changed", "## Acceptance criteria", "## Open points"):
            self.assertIn(heading, page)
        names = [n for cls in (TestCapture, TestHelpers, TestSummary, TestGate, TestAblationAndDocs)
                 for n in vars(cls) if n.startswith("test_a")]
        self.assertEqual(len(names), 14)
        for name in names:
            self.assertIn(f"`{name}`", page)
        self.assertIn("|Slice-13-Empty-Answers]]", (wiki / "Home.md").read_text(encoding="utf-8"))
        for name in ("Slice-4-Experiments.md", "Slice-9-README.md"):
            text = (wiki / name).read_text(encoding="utf-8")
            self.assertIn("prices now live in config.py; no prices.json is needed", text)
            self.assertNotIn("the cost bar is now 40% and prices live in config.py", text)
        self.assertIn("Answered in Slice 13", (wiki / "Slice-10-Models.md").read_text(encoding="utf-8"))
        self.assertIn("Confirmed in Slice 13", (wiki / "Slice-12-Cost-Bar.md").read_text(encoding="utf-8"))

    def test_a14_no_unused_imports(self):
        files = ["llm_client.py", "eval_runner.py", "metrics.py", "summarize.py", "ci_gate.py", "systems.py",
                 "tests/fakes.py", "tests/test_empty_answers.py"]
        self.assertEqual([p for f in files for p in unused_imports(ROOT / f)], [])
        for f in files:
            for n, line in enumerate((ROOT / f).read_text(encoding="utf-8").splitlines(), 1):
                if any(old in line for old in PRE_EXISTING_LONG.get(f, ())):
                    continue
                self.assertLessEqual(len(line), 110, f"{f}:{n}")


# Lines over 110 characters that were already there before this slice (E501 is ignored in ruff.toml).
PRE_EXISTING_LONG = {
    "summarize.py": {"| Spread across runs | p50 / p95 ms |"},
    "ci_gate.py": {"GRADER PROBLEM: fix the judge, not the model"},
    "eval_runner.py": {"if cfg.reasoning_effort else None)"},
}


if __name__ == "__main__":
    unittest.main()
