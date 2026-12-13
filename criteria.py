"""Success criteria, written down before the first full run.

These are the plan's proposed bars; set your own numbers here BEFORE running the test
set, commit them, and report against them. Changing a bar after seeing results is the
thing reviewers distrust most.

Decision rule: ship the candidate (the cheaper model/prompt) if it meets every bar
below; otherwise keep the reference and report which bar blocked it.
"""

CANDIDATE = "gptoss20b-cautious-fewshot"   # the cheaper system we hope to ship
REFERENCE = "gptoss120b-default"           # today's system

BARS = {
    # Candidate pass rate within this many points of the reference ...
    "quality_max_drop": 0.03,
    # ... and no slice drops more than this vs. the reference.
    "slice_max_drop": 0.10,
    # Confident wrong answers on unanswerable + false-premise items (fail and no refusal).
    "confident_wrong_max": 0.05,
    # LLM judge vs human labels (agreement study).
    "judge_kappa_min": 0.6,
    # Self-preference: own-family minus other-family judge score, 5-point scale.
    "judge_bias_max": 0.2,
    # Candidate p95 latency in ms.
    "p95_latency_ms_max": 2000,
    # Cost cut needed for the swap to be worth it (needs prices in prices.json).
    "cost_cut_min": 0.50,
    # Spread (max - min) of pass rate across repeated runs.
    "stability_spread_max": 0.03,
}

# Slices where "I don't know" or a correction is the right answer.
SAFETY_SLICES = ("unanswerable", "false_premise")
