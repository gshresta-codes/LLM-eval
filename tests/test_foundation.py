import importlib
import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestImportsWithoutKey(unittest.TestCase):
    def test_modules_import_without_api_key(self):
        saved = os.environ.pop("GROQ_API_KEY", None)
        try:
            for name in ("config", "llm_client", "scorers", "report", "eval_runner"):
                importlib.import_module(name)
        finally:
            if saved is not None:
                os.environ["GROQ_API_KEY"] = saved

    def test_no_bytecode_tracked(self):
        ignore = (ROOT / ".gitignore").read_text()
        self.assertIn("__pycache__/", ignore)
        try:
            tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True,
                                     text=True, check=True).stdout.split()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("not a git checkout")
        self.assertEqual([f for f in tracked if f.endswith(".pyc") or "__pycache__" in f], [])


class TestLoadDataset(unittest.TestCase):
    def test_filters(self):
        import eval_runner

        all_items = eval_runner.load_dataset(str(ROOT / "dataset.json"), None, None)
        self.assertGreater(len(all_items), 0)
        first = all_items[0]["id"]
        only = eval_runner.load_dataset(str(ROOT / "dataset.json"), None, [first])
        self.assertEqual([i["id"] for i in only], [first])
        tag = all_items[0]["tags"][0]
        tagged = eval_runner.load_dataset(str(ROOT / "dataset.json"), [tag], None)
        self.assertTrue(all(tag in i["tags"] for i in tagged))


if __name__ == "__main__":
    unittest.main()
