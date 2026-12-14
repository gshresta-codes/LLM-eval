# ─────────────────────────────────────────────
#  config.py  –  Defaults for a run (every value can be overridden on the CLI)
# ─────────────────────────────────────────────

# Groq shut down the Llama 3.x models this project started with on 2026-08-16
# (console.groq.com/docs/deprecations). check_models.py fails CI when any model named in
# this file, systems.py or agreement.py is no longer served.

# Model to evaluate: the reference system (production model on Groq).
TARGET_MODEL = "openai/gpt-oss-120b"

# LLM judge. A judge from a different family than the systems it grades avoids
# self-preference bias; the same-family judge is kept for the agreement study.
# Qwen 3.8 27B is a Groq *preview* model: the weekly model check catches its removal.
JUDGE_MODEL = "qwen/qwen3.8-27b"
CROSS_FAMILY_JUDGE = JUDGE_MODEL
SAME_FAMILY_JUDGE = "openai/gpt-oss-120b"

# Extra request parameters per model-id prefix. Both families reason before answering:
# gpt-oss returns its reasoning in a separate field, and Qwen puts it in <think> tags in
# the answer unless told not to. Low/no reasoning keeps answers inside the token limit.
MODEL_PARAMS = {
    "openai/gpt-oss": {"reasoning_effort": "low"},
    "qwen/": {"reasoning_effort": "none"},
}

# Groq list prices in USD per 1M tokens, checked on PRICES_AS_OF at PRICES_URL. They are
# list prices with no prompt-cache or batch discount. Re-check them by hand before a run,
# and never change them after a run exists (use summarize.py --prices for a sensitivity
# line instead). Only these two models have a price: never invent one.
PRICES_AS_OF = "2026-12-12"
PRICES_URL = "https://groq.com/pricing"
PRICES = {
    "openai/gpt-oss-20b": {"input": 0.17, "output": 0.36},
    "openai/gpt-oss-120b": {"input": 0.33, "output": 0.71},
}

# Judge prompt style: "scale5" (1-5 score) or "binary" (CORRECT / INCORRECT)
JUDGE_MODE = "scale5"

# Sampling for the model under evaluation. 0 keeps runs comparable.
TEMPERATURE = 0.0

# Max tokens for the model being evaluated
MAX_TOKENS = 1024

# Name of the system prompt in prompts.py
PROMPT_NAME = "default"

# Path to your evaluation dataset
DATASET_PATH = "dataset.json"

# Output file for results
RESULTS_PATH = "results.json"

# Default scorer: "llm_judge" | "exact_match" | "human"
DEFAULT_SCORER = "llm_judge"

# LLM judge score threshold to consider a response "passing" (1–5 scale)
PASS_THRESHOLD = 3

# Kept for backwards compatibility; prompts.py is the source of truth.
from prompts import PROMPTS as _PROMPTS  # noqa: E402

SYSTEM_PROMPT = _PROMPTS["default"]
