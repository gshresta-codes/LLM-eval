# Slice 0: Foundation

Makes the project installable, testable offline and clean to clone. Every later slice builds on it.

## What changed

- `llm_client.py`: the Groq client is created on first use instead of at import, so modules import without the SDK or an API key.
- `requirements.txt` (`groq`) and `requirements-dev.txt` (adds `pytest`, `ruff`); `ruff.toml`.
- `.gitignore`; the committed `__pycache__/` folder is removed.
- `tests/fakes.py`: `FakeGroq`, a stand-in for `client.chat.completions.create` that records calls and returns scripted replies.
- Tests are `unittest.TestCase` classes, so they run with `pytest` in CI and with plain `python -m unittest` where pytest is not installed.

## Acceptance criteria

| # | Criterion | Verified by |
|---|---|---|
| 1 | All modules import with no `GROQ_API_KEY` and no network | `test_modules_import_without_api_key` |
| 2 | No bytecode tracked; `__pycache__/` ignored | `test_no_bytecode_tracked`, `git ls-files` |
| 3 | Dataset filters by tag and id still work | `TestLoadDataset.test_filters` |
| 4 | Test suite runs offline | `python -m unittest discover -s tests -t .`: 3 tests, OK |

## How to run

```bash
pip install -r requirements-dev.txt
python -m pytest            # or: python -m unittest discover -s tests -t .
```
