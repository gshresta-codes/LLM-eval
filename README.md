# 🧪 LLM Evaluation Project — Groq

Evaluate LLM responses on Q&A tasks using **Groq's free API** (Llama 3.3 70B).
No credit card required.

---

## ⚙️ Setup

### 1. Get a free Groq API key
1. Go to → **console.groq.com**
2. Sign up for free
3. Click **"API Keys"** in the left sidebar
4. Click **"Create API Key"** and copy it (starts with `gsk_...`)

### 2. Set your API key (PowerShell)
```powershell
$env:GROQ_API_KEY = "gsk_your_key_here"
```

To make it permanent (so you don't retype it every session):
```powershell
[System.Environment]::SetEnvironmentVariable("GROQ_API_KEY", "gsk_your_key_here", "User")
```
Then **restart your terminal**.

### 3. Install dependencies
```powershell
pip install -r requirements.txt          # add requirements-dev.txt for tests
```

### 4. Run your first eval
```powershell
python eval_runner.py --scorer exact_match
```

---

## 🚀 Usage

```powershell
python eval_runner.py                                    # defaults from config.py
python eval_runner.py --scorer llm_judge                 # LLM judge (1-5 scale by default)
python eval_runner.py --scorer exact_match               # keyword check, no judge calls
python eval_runner.py --scorer human                     # you score each response manually
python eval_runner.py --model llama-3.1-8b-instant       # evaluate a different Groq model
python eval_runner.py --prompt cautious                  # system prompt from prompts.py
python eval_runner.py --temperature 0.7 --max-tokens 128
python eval_runner.py --judge-model openai/gpt-oss-120b  # cross-family judge
python eval_runner.py --judge-mode binary --no-rubric    # judge variants
python eval_runner.py --split dev --slices false_premise # dataset filters
python eval_runner.py --tags python --ids q001 q003
python eval_runner.py --run-name 8b-cautious --out runs/8b-cautious.json
python report.py                                         # reprint last report
```

Each result file records the run name, the full config (model, prompt text, temperature,
judge settings) and the git commit, so any number can be traced to the code that made it.
Answers are cached in `.cache/answers/` (use `--no-cache` to bypass; `--run-index N` keeps
repeat runs separate), and rate-limited calls are retried with backoff.

Run the tests (no API key needed):
```powershell
python -m pytest            # or: python -m unittest discover -s tests -t .
```

---

## 📊 Scorer Guide

| Scorer | Best for | Speed |
|---|---|---|
| `llm_judge` | Open-ended, nuanced answers; unparseable verdicts count as fails | ~1s/item |
| `exact_match` | Factual answers; checks `must_include` facts (or `expected`) and `must_not_say` | Instant |
| `human` | Ground truth, calibration | Manual |

---

## 📁 Project Structure

```
llm-eval/
├── eval_runner.py   ← Main entry point (CLI flags override config.py)
├── scorers.py       ← Three scoring strategies + judge prompt/parser
├── llm_client.py    ← Groq client, retries, answer cache
├── prompts.py       ← Named system prompts (default, minimal, cautious, none)
├── report.py        ← CLI report printer
├── config.py        ← Defaults (model, judge, temperature, threshold)
├── tests/           ← Offline tests (fake Groq client)
├── dataset.json     ← Your evaluation dataset
└── results.json     ← Created after each run
```

---

## ➕ Adding Your Own Questions

Edit `dataset.json`:

```json
{
  "id": "q009",
  "input": "Your question here",
  "expected": "The ideal answer",
  "tags": ["your-tag"]
}
```

---

## 🆓 Groq Free Tier Limits

- 30 requests/minute
- 14,400 requests/day
- 6,000 tokens/minute

More than enough for running hundreds of eval runs per day.
