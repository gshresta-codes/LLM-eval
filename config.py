# ─────────────────────────────────────────────
#  config.py  –  Defaults for a run (every value can be overridden on the CLI)
# ─────────────────────────────────────────────

# Model to evaluate (free on Groq)
TARGET_MODEL = "llama-3.3-70b-versatile"

# Model used as the LLM judge. Llama judging Llama risks self-preference bias;
# a cross-family judge is available with --judge-model openai/gpt-oss-120b.
JUDGE_MODEL = "llama-3.3-70b-versatile"
CROSS_FAMILY_JUDGE = "openai/gpt-oss-120b"

# Judge prompt style: "scale5" (1-5 score) or "binary" (CORRECT / INCORRECT)
JUDGE_MODE = "scale5"

# Sampling for the model under evaluation. 0 keeps runs comparable.
TEMPERATURE = 0.0

# Max tokens for the model being evaluated
MAX_TOKENS = 512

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
