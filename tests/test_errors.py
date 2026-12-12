"""Slice 7 acceptance tests: failure export, tagging, report."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import errors


def write_experiment(d: Path) -> Path:
    exp = d / "exp"
    exp.mkdir()
    rows = [
        {"id": "fp1", "slice": "false_premise", "input": "Why X?", "expected": "X is false",
         "actual": "Because Y.", "checks": {"refusal": False},
         "score_result": {"passed": False, "reason": "accepted premise"}},
        {"id": "if1", "slice": "instruction_following", "input": "2 bullets", "expected": "-a\n-b",
         "actual": "a, b, c", "checks": {"refusal": False, "format_ok": False},
         "score_result": {"passed": False, "reason": "format"}},
        {"id": "ok1", "slice": "easy_factual", "input": "Q", "expected": "A", "actual": "A",
         "score_result": {"passed": True, "reason": "ok"}},
    ]
    files = []
    for sys_id in ("llama8b-minimal", "llama70b-default", "gptoss20b"):
        path = exp / f"{sys_id}__run0.json"
        path.write_text(json.dumps({"results": rows}))
        files.append({"system": sys_id, "run_index": 0, "path": str(path)})
    (exp / "manifest.json").write_text(json.dumps({"files": files}))
    return exp


class TestErrors(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.exp = write_experiment(self.d)
        self.file = self.d / "failures.json"

    def test_export_only_failures_of_chosen_systems_with_suggestions(self):
        out = errors.export(self.exp, ["llama8b-minimal", "llama70b-default"], self.file)
        self.assertEqual(len(out), 4)
        self.assertEqual({f["system"] for f in out}, {"llama8b-minimal", "llama70b-default"})
        sugg = {f["id"]: f["suggested"] for f in out}
        self.assertEqual(sugg, {"fp1": "false_premise", "if1": "instruction"})

    def test_tag_report_and_reexport_keeps_tags(self):
        errors.export(self.exp, ["llama8b-minimal", "llama70b-default"], self.file)
        answers = iter(["", "8B accepts the premise; cautious prompt fixes it",
                        "6", "", "", "", "", ""])
        with redirect_stdout(io.StringIO()):
            errors.tag(self.file, input_fn=lambda _: next(answers))
        tagged = json.loads(self.file.read_text())
        self.assertEqual([f["category"] for f in tagged], ["false_premise", "instruction",
                                                         "false_premise", "instruction"])
        text = errors.report(self.file)
        self.assertIn("| Accepted false premise | 1 | 1 |", text)
        self.assertIn("Worked examples", text)
        errors.export(self.exp, ["llama8b-minimal", "llama70b-default"], self.file)
        again = json.loads(self.file.read_text())
        self.assertTrue(all(f["category"] for f in again))

    def test_reexport_of_fewer_systems_keeps_other_tags(self):
        both = ["llama8b-minimal", "llama70b-default"]
        errors.export(self.exp, both, self.file)
        tagged = json.loads(self.file.read_text())
        for f in tagged:
            f["category"] = "factual"
        self.file.write_text(json.dumps(tagged))
        errors.export(self.exp, ["llama8b-minimal"], self.file)
        errors.export(self.exp, both, self.file)
        again = json.loads(self.file.read_text())
        self.assertEqual(len(again), 4)
        self.assertTrue(all(f["category"] == "factual" for f in again))

    def test_report_handles_rows_without_slice(self):
        self.file.write_text(json.dumps([
            {"system": "s", "id": "a", "slice": None, "input": "q", "expected": "e", "actual": "x",
             "category": "factual", "note": ""},
            {"system": "s", "id": "b", "slice": "multi_step", "input": "q", "expected": "e",
             "actual": "x", "category": "reasoning", "note": ""}]))
        self.assertIn("unknown: Factual error (1)", errors.report(self.file))

    def test_quit_saves_progress(self):
        errors.export(self.exp, ["llama8b-minimal"], self.file)
        answers = iter(["1", "", "q"])
        with redirect_stdout(io.StringIO()):
            errors.tag(self.file, input_fn=lambda _: next(answers))
        tagged = json.loads(self.file.read_text())
        self.assertEqual([f["category"] for f in tagged], ["factual", None])


if __name__ == "__main__":
    unittest.main()
