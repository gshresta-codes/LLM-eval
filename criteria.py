"""Success criteria, written down before the first full run.

These are the plan's proposed bars; set your own numbers here BEFORE running the test
set, commit them, and report against them. Changing a bar after seeing results is the
thing reviewers distrust most.

Decision rule: the candidate (the cheaper model/prompt) must meet every bar below.
summarize.py turns the bars into one of three outcomes:

- keep: the candidate misses a quality bar (QUALITY_BARS). Keep gpt-oss-120b whatever
  the saving, and report which bar blocked it. It is also "keep" when every quality bar
  measured passes but the cost cut is below cost_cut_min.
- undecided: the reference or candidate was not run, a bar in MUST_MEASURE has no
  value, or the cost cut could not be computed.
- switch: no quality bar is missed and the cost cut meets the bar. Any quality bar
  that could not be measured here (the judge bars, and latency or stability when
  missing) is listed as still to confirm before acting.

The study tests the two hypotheses in HYPOTHESES below. They restate the bars in BARS in
plain words; the numbers come from BARS, not the other way round.
"""

HYPOTHESES = (
    ("H1 (the swap): On the 200 test questions, gpt-oss-20b with the cautious prompt and two worked "
     "examples does as well as gpt-oss-120b with its original prompt, and costs at least 40% less. "
     "Doing as well means all of these hold: its pass rate is no more than 3 points lower and the two "
     "95% confidence intervals overlap; no question group drops by more than 10 points; no more than "
     "5% of its answers to unanswerable and false-premise questions are confidently wrong; 95% of its "
     "responses arrive in under 2 seconds; and its pass rate varies by less than 3 points across 3 "
     "repeat runs. Cost is per 1,000 questions at Groq's list prices of 12 December 2026. Both models "
     "are used as Groq serves them on its free tier, with that tier's daily limits."),
    ("H2 (the judge): The LLM judge from a different model family, Qwen 3.8 27B, agrees with blind "
     "human labels well enough to replace a person reading answers: Cohen's kappa of at least 0.6 on "
     "150 hand-labelled answers, and a self-preference gap under 0.2 points on the 1 to 5 scale."),
)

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
    # Cost cut needed for the swap to be worth it. Switching models costs a
    # week of engineering and re-testing, plus the risk of worse answers; below a 40%
    # saving that is not worth it for a customer-facing assistant. At list prices with
    # the same number of tokens, the switch saves about 49% (config.PRICES).
    "cost_cut_min": 0.40,
    # Spread (max - min) of pass rate across repeated runs.
    "stability_spread_max": 0.03,
}

# Slices where "I don't know" or a correction is the right answer.
SAFETY_SLICES = ("unanswerable", "false_premise")

# Every bar except cost. A miss on any of these means keep the reference.
QUALITY_BARS = tuple(k for k in BARS if k != "cost_cut_min")
# Quality bars an experiment must answer before any recommendation is made.
MUST_MEASURE = ("quality_max_drop", "slice_max_drop", "confident_wrong_max")
