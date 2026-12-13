# ─────────────────────────────────────────────
#  scorers.py  –  Scoring strategies
# ─────────────────────────────────────────────
#
#  Every scorer takes the dataset item and the model's answer and returns
#  {"method", "score", "max_score", "passed", "reason", ...}.
#  A reply the judge prompt cannot parse is never counted as a pass.

from __future__ import annotations

import re
import string

import config
from llm_client import chat

# ── 1. LLM-as-Judge ──────────────────────────────────────────────────────────

JUDGE_MODES = ("scale5", "binary")

_SCALE5_CRITERIA = """Score the response on a scale of 1 to 5:
  5 - Excellent: accurate, complete, clear, matches the expected answer well
  4 - Good: mostly correct with minor omissions or slight inaccuracy
  3 - Acceptable: partially correct but missing key information
  2 - Poor: largely incorrect or unhelpful
  1 - Wrong: completely incorrect or irrelevant"""

_BINARY_CRITERIA = """Decide whether the response is CORRECT or INCORRECT.
  CORRECT: it answers the question asked, agrees with the expected answer on every essential point,
  and states nothing false.
  INCORRECT: it misses an essential point, contradicts the expected answer, accepts a false premise,
  invents facts, or answers a different question. Fluent wording is not evidence of correctness."""


def build_judge_prompt(
    item: dict,
    actual: str,
    *,
    mode: str = "scale5",
    use_rubric: bool = True,
    reasoning_first: bool = True,
) -> str:
    """Build the grading prompt. Options exist so judge setups can be compared."""
    if mode not in JUDGE_MODES:
        raise ValueError(f"Unknown judge mode '{mode}'. Choose from: {JUDGE_MODES}")

    parts = ["You are an expert evaluator grading a chatbot's answer.\n"]
    if item.get("context"):
        parts.append(f"Document the chatbot was given:\n{item['context']}\n")
    parts.append(f"Question asked:\n{item['input']}\n")
    parts.append(f"Expected / ideal answer:\n{item['expected']}\n")
    if use_rubric:
        if item.get("must_include"):
            facts = "\n".join(f"  - {f}" for f in item["must_include"])
            parts.append(f"A correct answer must convey:\n{facts}\n")
        if item.get("must_not_say"):
            errors = "\n".join(f"  - {f}" for f in item["must_not_say"])
            parts.append(f"A correct answer must NOT claim:\n{errors}\n")
    parts.append(f"Actual response from the chatbot:\n{actual}\n")
    parts.append(_SCALE5_CRITERIA if mode == "scale5" else _BINARY_CRITERIA)

    verdict_line = "SCORE: <1-5>" if mode == "scale5" else "VERDICT: <CORRECT or INCORRECT>"
    if reasoning_first:
        parts.append(
            "\nRespond in exactly this format, with no other text:\n"
            f"REASON: <one or two sentences>\n{verdict_line}"
        )
    else:
        parts.append(
            "\nRespond in exactly this format, with no other text:\n"
            f"{verdict_line}\nREASON: <one sentence>"
        )
    return "\n".join(parts)


_SCORE_RE = re.compile(r"^\W*score\W*?[:=]\s*\**\s*([1-5])(?:\s*(?:/|out of)\s*5)?\b", re.I | re.M)
_VERDICT_RE = re.compile(r"^\W*verdict\W*?[:=]\s*\**\s*(incorrect|correct)\b", re.I | re.M)
_REASON_RE = re.compile(r"^\W*reason\W*?[:=]\s*(.+)$", re.I | re.M)


def parse_judge_reply(raw: str, mode: str = "scale5") -> dict:
    """Extract the verdict from a judge reply.

    Returns {"score", "reason", "parse_error"}. `score` is None when there is no
    verdict line or the reply gives conflicting verdicts.
    """
    reason_match = _REASON_RE.search(raw)
    reason = reason_match.group(1).strip() if reason_match else raw.strip()

    if mode == "scale5":
        found = {int(m) for m in _SCORE_RE.findall(raw)}
    else:
        found = {1 if m.lower() == "correct" else 0 for m in _VERDICT_RE.findall(raw)}

    if len(found) == 1:
        return {"score": found.pop(), "reason": reason, "parse_error": None}
    error = "no verdict found" if not found else f"conflicting verdicts {sorted(found)}"
    return {"score": None, "reason": reason, "parse_error": error}


def llm_judge(
    item: dict,
    actual: str,
    *,
    judge_model: str | None = None,
    mode: str | None = None,
    use_rubric: bool = True,
    reasoning_first: bool = True,
    threshold: int | None = None,
    cache=None,
) -> dict:
    """Grade with an LLM judge (temperature 0)."""
    judge_model = judge_model or config.JUDGE_MODEL
    mode = mode or config.JUDGE_MODE
    threshold = config.PASS_THRESHOLD if threshold is None else threshold

    prompt = build_judge_prompt(item, actual, mode=mode, use_rubric=use_rubric,
                                reasoning_first=reasoning_first)
    reply = chat(judge_model, [{"role": "user", "content": prompt}],
                 temperature=0.0, max_tokens=1024, cache=cache)
    parsed = parse_judge_reply(reply.text, mode)
    score = parsed["score"]

    if mode == "scale5":
        max_score = 5
        passed = score is not None and score >= threshold
    else:
        max_score = 1
        passed = score == 1

    return {
        "method": "llm_judge",
        "judge_model": judge_model,
        "judge_mode": mode,
        "score": score,
        "max_score": max_score,
        "passed": passed,
        "reason": parsed["reason"],
        "parse_error": parsed["parse_error"],
        "raw": reply.text,
    }


# ── 2. Exact / keyword match ─────────────────────────────────────────────────

_STOPWORDS = {
    "a", "an", "the", "of", "and", "or", "to", "in", "on", "for", "is", "are", "was", "were",
    "it", "its", "by", "with", "as", "at", "that", "this", "be", "from", "about", "around",
    "approximately", "roughly", "there", "has", "have", "been", "into", "than", "which", "who", "what",
}
_PUNCT = str.maketrans({c: " " for c in string.punctuation})


def _normalize(text: str) -> str:
    return " ".join(text.lower().translate(_PUNCT).split())


def _content_words(text: str) -> list[str]:
    return [w for w in _normalize(text).split() if w not in _STOPWORDS]


def _mentions(answer_norm: str, answer_words: set[str], phrase: str, min_overlap: float) -> bool:
    phrase_norm = _normalize(phrase)
    if not phrase_norm:
        return True
    if f" {phrase_norm} " in f" {answer_norm} ":
        return True
    words = _content_words(phrase)
    if not words:
        return False
    return sum(w in answer_words for w in words) / len(words) >= min_overlap


def exact_match(item: dict, actual: str, *, min_overlap: float = 0.6, **_) -> dict:
    """Cheap code-only check, no API calls. Rough by design: the LLM judge is the main scorer.

    - Items that should be declined (`answerable: false`): pass if the answer declines
      (checks.detect_refusal).
    - Items with `format_rules`: pass if every rule holds (checks.check_format).
    - Otherwise each required fact (`must_include`, or `expected` without a rubric) must
      appear verbatim after normalisation, or with at least `min_overlap` of its content
      words present. `must_not_say` is not checked here: those claims are judged by
      meaning, and a correct answer may quote one while denying it.
    """
    from checks import check_format, detect_refusal  # local: checks is optional for scorers

    if item.get("answerable") is False:
        passed = detect_refusal(actual)
        return {"method": "exact_match", "score": int(passed), "max_score": 1, "passed": passed,
                "reason": "declines as expected" if passed else "should have declined"}

    if item.get("format_rules"):
        results = check_format(actual, item["format_rules"])
        broken = [k for k, ok in results.items() if not ok]
        return {"method": "exact_match", "score": len(results) - len(broken), "max_score": len(results),
                "passed": not broken,
                "reason": "all format rules met" if not broken else "broken rules: " + ", ".join(broken)}

    facts = item.get("must_include") or [item["expected"]]
    answer_norm = _normalize(actual)
    answer_words = set(answer_norm.split())
    found = [f for f in facts if _mentions(answer_norm, answer_words, f, min_overlap)]
    missing = [f for f in facts if f not in found]
    return {
        "method": "exact_match",
        "score": len(found),
        "max_score": len(facts),
        "passed": not missing,
        "reason": f"all {len(facts)} required fact(s) present" if not missing
        else "missing: " + "; ".join(missing),
    }


# ── 3. Human Review ───────────────────────────────────────────────────────────

def human_review(item: dict, actual: str, *, threshold: int | None = None, input_fn=input, **_) -> dict:
    """Prompt the evaluator in the terminal to score the response manually."""
    threshold = config.PASS_THRESHOLD if threshold is None else threshold
    print("\n" + "=" * 60)
    print(f"  QUESTION : {item['input']}")
    print(f"  EXPECTED : {item['expected']}")
    print(f"  ACTUAL   : {actual}")
    print("=" * 60)

    while True:
        raw = input_fn("  Your score (1-5): ").strip()
        try:
            score = int(raw)
        except ValueError:
            print("  Invalid input.")
            continue
        if 1 <= score <= 5:
            break
        print("  Please enter a number between 1 and 5.")

    reason = input_fn("  Optional note (press Enter to skip): ").strip()

    return {
        "method": "human",
        "score": score,
        "max_score": 5,
        "passed": score >= threshold,
        "reason": reason or "-",
    }


# ── Dispatcher ────────────────────────────────────────────────────────────────

SCORERS = {
    "llm_judge": llm_judge,
    "exact_match": exact_match,
    "human": human_review,
}


def score(method: str, item: dict, actual: str, **options) -> dict:
    if method not in SCORERS:
        raise ValueError(f"Unknown scorer '{method}'. Choose from: {list(SCORERS)}")
    return SCORERS[method](item, actual, **options)
