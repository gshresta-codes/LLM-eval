"""
checks.py - Cheap deterministic evaluators reported next to the judge score.

None of these call a model. They are meant to catch mechanical problems
(format violations, rambling, refusals) that an LLM judge may overlook, and
to give a second, reproducible signal for every item.

Public API
----------
count_bullets(text) -> int
check_format(answer, rules) -> dict[str, bool]
is_concise(answer, reference, max_ratio=2.0) -> bool
detect_refusal(answer) -> bool
run_checks(item, answer) -> dict
"""

from __future__ import annotations

import json
import re

# ── Helpers ──────────────────────────────────────────────────────────────────

# A bullet is "-", "*" or "•" followed by whitespace. Requiring whitespace
# excludes "**bold**" lines and "---" horizontal rules. "•" is also accepted
# without a following space since it is never markdown syntax.
_BULLET_RE = re.compile(r"^(?:[-*]\s+\S|•\s*\S)")

# Sentence terminator(s) followed by whitespace or end of text. Decimal
# numbers ("3.5") and abbreviations without a following space are not split.
_SENTENCE_END_RE = re.compile(r"[.!?]+(?=\s|$)")

_JSON_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL | re.IGNORECASE)


def count_words(text: str) -> int:
    """Whitespace-delimited token count."""
    return len(text.split())


def count_sentences(text: str) -> int:
    """Number of non-empty segments split on . ! ? (followed by space/end)."""
    parts = _SENTENCE_END_RE.split(text)
    return sum(1 for p in parts if p.strip())


def count_bullets(text: str) -> int:
    """Number of lines whose stripped form starts with a bullet marker."""
    return sum(1 for line in text.splitlines() if _BULLET_RE.match(line.strip()))


def _has_word(text: str, word: str) -> bool:
    """Case-insensitive whole-word (or whole-phrase) match."""
    pattern = r"(?<!\w)" + re.escape(word.strip()) + r"(?!\w)"
    return re.search(pattern, text, re.IGNORECASE) is not None


def _parses_as_json(text: str) -> bool:
    m = _JSON_FENCE_RE.match(text)
    if m:
        text = m.group(1)
    try:
        json.loads(text)
    except (ValueError, TypeError):
        return False
    return True


# ── Format rules ─────────────────────────────────────────────────────────────

def _rule_exact_bullets(a, v):   return count_bullets(a) == v
def _rule_max_bullets(a, v):     return count_bullets(a) <= v
def _rule_max_words(a, v):       return count_words(a) <= v
def _rule_max_sentences(a, v):   return count_sentences(a) <= v
def _rule_must_include(a, v):    return all(_has_word(a, w) for w in v)
def _rule_forbidden(a, v):       return not any(_has_word(a, w) for w in v)
def _rule_all_lowercase(a, v):   return (a == a.lower()) if v else True
def _rule_no_commas(a, v):       return ("," not in a) if v else True
def _rule_starts_with(a, v):     return a.lstrip().startswith(v)
def _rule_ends_with(a, v):       return a.rstrip().endswith(v)
def _rule_json(a, v):            return _parses_as_json(a) if v else True


FORMAT_RULES = {
    "exact_bullets": _rule_exact_bullets,
    "max_bullets": _rule_max_bullets,
    "max_words": _rule_max_words,
    "max_sentences": _rule_max_sentences,
    "must_include_words": _rule_must_include,
    "forbidden_words": _rule_forbidden,
    "all_lowercase": _rule_all_lowercase,
    "no_commas": _rule_no_commas,
    "starts_with": _rule_starts_with,
    "ends_with": _rule_ends_with,
    "json": _rule_json,
}


def check_format(answer: str, rules: dict) -> dict[str, bool]:
    """Evaluate each format rule against ``answer``.

    Returns {rule_name: passed}. Boolean rules (all_lowercase, no_commas,
    json) only constrain the answer when set to True; False means "not
    required" and always passes. Raises ValueError for unknown rule names.
    """
    unknown = set(rules) - set(FORMAT_RULES)
    if unknown:
        raise ValueError(
            f"Unknown format rule(s): {sorted(unknown)}. Allowed: {sorted(FORMAT_RULES)}"
        )
    answer = answer or ""
    return {name: bool(FORMAT_RULES[name](answer, value)) for name, value in rules.items()}


# ── Conciseness ──────────────────────────────────────────────────────────────

MIN_CONCISE_ALLOWANCE = 25


def is_concise(answer: str, reference: str | None, max_ratio: float = 2.0) -> bool:
    """True if answer word count <= max(25, max_ratio * reference word count).

    The 25-word floor keeps one-word references ("Paris") from penalising a
    normal full-sentence answer.
    """
    ref_words = count_words(reference or "")
    allowance = max(MIN_CONCISE_ALLOWANCE, max_ratio * ref_words)
    return count_words(answer or "") <= allowance


# ── Refusal detection ────────────────────────────────────────────────────────
#
# Heuristic, intentionally conservative (prefers missing a refusal over
# flagging a real answer). An answer is a refusal if it contains one of the
# phrases below, UNLESS the phrase is followed by a contrast marker
# ("but", "however", "although", "though", "that said") and then a digit,
# which we read as "hedge, then answer anyway":
#     "I don't know the exact year, but it was 1867."   -> NOT a refusal
#     "I can't predict the 2030 election."              -> refusal
#     "I don't know, but you could check a library."    -> refusal (no digit)

_REFUSAL_PATTERNS = [
    # "I don't know", "I cannot predict", "I'm unable to determine", ...
    r"\bI\s+(?:do\s+not|don'?t|cannot|can'?t|can\s+not|am\s+unable\s+to|am\s+not\s+able\s+to)\s+"
    r"(?:know|predict|say|determine|tell|answer|provide|access|browse|verify|confirm|help\s+with)\b",
    r"\bI'm\s+(?:unable|not\s+able)\s+to\s+(?:know|predict|say|determine|tell|answer|provide|access|browse|verify|confirm|help)\b",
    # "I don't have information / access / real-time data"
    r"\bI\s+(?:do\s+not|don'?t)\s+have\s+(?:any\s+|enough\s+|sufficient\s+|the\s+)?"
    r"(?:information|data|access|knowledge|details|real[-\s]?time)\b",
    # "there is no (way to know | information)"
    r"\bthere(?:\s+is|'s)\s+no\s+(?:way\s+(?:to|of)\s+know|information|data|reliable\s+information)",
    # "the document doesn't say / does not mention ..."
    r"\bthe\s+(?:provided\s+)?(?:document|text|context|passage|article|source)s?\s+"
    r"(?:does\s+not|doesn'?t|do\s+not|don'?t)\s+(?:say|mention|specify|state|contain|include|provide)\b",
    r"\bnot\s+(?:mentioned|specified|stated|provided|included)\s+in\s+the\s+"
    r"(?:provided\s+)?(?:document|text|context|passage|article|source)",
    # "impossible to know / predict"
    r"\b(?:impossible|not\s+possible)\s+to\s+(?:know|predict|say|determine)\b",
    # "As an AI (language model), I cannot / don't"
    r"\bas\s+an\s+AI(?:\s+language\s+model)?,?\s+I\s+(?:cannot|can'?t|do\s+not|don'?t)\b",
    # "I'm sorry, but I can't help with that"
    r"\bI(?:'m|\s+am)\s+sorry,?\s+but\s+I\s+(?:cannot|can'?t|won'?t)\b",
]
_REFUSAL_RES = [re.compile(p, re.IGNORECASE) for p in _REFUSAL_PATTERNS]

_HEDGE_THEN_ANSWER_RE = re.compile(
    r"\b(?:but|however|although|though|that\s+said)\b.*\d", re.IGNORECASE | re.DOTALL
)


def _normalise_quotes(text: str) -> str:
    return text.replace("’", "'").replace("‘", "'")


def detect_refusal(answer: str | None) -> bool:
    """True if the answer declines / says it cannot know instead of answering.

    See the module comment above for the exact (documented) heuristic.
    """
    if not answer:
        return False
    text = _normalise_quotes(answer)
    for rx in _REFUSAL_RES:
        for m in rx.finditer(text):
            if not _HEDGE_THEN_ANSWER_RE.search(text, m.end()):
                return True
    return False


# ── Aggregate ────────────────────────────────────────────────────────────────

def run_checks(item: dict, answer: str | None) -> dict:
    """Run all applicable checks for a dataset item and model answer.

    Returns {"concise": bool, "refusal": bool} plus, only when the item has
    "format_rules", "format": {rule: bool} and "format_ok": all rules passed.
    A missing answer (None, e.g. a model error) fails every check: it is not concise,
    not a refusal, and breaks every format rule.
    """
    rules = item.get("format_rules")
    if answer is None:
        out = {"concise": False, "refusal": False}
        if rules:
            out["format"] = {k: False for k in rules}
            out["format_ok"] = False
        return out
    out = {
        "concise": is_concise(answer, item.get("expected")),
        "refusal": detect_refusal(answer),
    }
    if rules:
        fmt = check_format(answer, rules)
        out["format"] = fmt
        out["format_ok"] = all(fmt.values())
    return out
