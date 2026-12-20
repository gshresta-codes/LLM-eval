"""
metrics.py - Statistical helpers for evaluation results.

Pure, deterministic functions (stdlib only). Booleans are treated as 0/1.

Conventions
-----------
* "passed" lists are lists of bool, one entry per evaluated item.
* Paired functions (``paired_bootstrap_diff``, ``mcnemar``) take two lists
  aligned on the same items: ``a`` is the baseline system, ``b`` the new one.
* For judge-vs-human agreement (``confusion_matrix``), the *positive* class
  is FAIL, because that is the class an automated judge must catch.
"""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from typing import Hashable, Iterable, Sequence


# ── Basic rates and confidence intervals ─────────────────────────────────────

def pass_rate(passed: Sequence[bool]) -> float:
    """Fraction of True values. Returns 0.0 for an empty list."""
    if not passed:
        return 0.0
    return sum(1 for p in passed if p) / len(passed)


def wilson_ci(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion k/n.

    Well behaved for small n and for k == 0 or k == n (unlike the normal
    approximation). Returns (0.0, 1.0) when n == 0 (no information).
    """
    if n <= 0:
        return (0.0, 1.0)
    if not 0 <= k <= n:
        raise ValueError(f"k must be in [0, n], got k={k}, n={n}")
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    return (max(0.0, center - half), min(1.0, center + half))


def _mean(values: Sequence[float]) -> float:
    return sum(float(v) for v in values) / len(values)


def bootstrap_ci(
    values: Sequence[float | bool],
    n_boot: int = 10000,
    alpha: float = 0.05,
    seed: int = 0,
) -> tuple[float, float]:
    """Percentile bootstrap confidence interval for the mean of ``values``.

    Deterministic for a given ``seed``. Raises ValueError on empty input.
    """
    if not values:
        raise ValueError("bootstrap_ci requires at least one value")
    data = [float(v) for v in values]
    n = len(data)
    rng = random.Random(seed)
    means = [sum(rng.choices(data, k=n)) / n for _ in range(n_boot)]
    return (percentile(means, 100 * alpha / 2), percentile(means, 100 * (1 - alpha / 2)))


def paired_bootstrap_diff(
    a: Sequence[bool | float],
    b: Sequence[bool | float],
    n_boot: int = 10000,
    alpha: float = 0.05,
    seed: int = 0,
) -> tuple[float, float, float]:
    """Paired bootstrap of mean(b) - mean(a) for two systems on the same items.

    Items are resampled jointly, so per-item difficulty cancels out.
    Returns (mean_diff, lo, hi) where mean_diff is the observed difference.
    """
    if len(a) != len(b):
        raise ValueError("a and b must have the same length (paired items)")
    if not a:
        raise ValueError("paired_bootstrap_diff requires at least one pair")
    diffs = [float(y) - float(x) for x, y in zip(a, b)]
    lo, hi = bootstrap_ci(diffs, n_boot=n_boot, alpha=alpha, seed=seed)
    return (_mean(diffs), lo, hi)


def mcnemar(a: Sequence[bool], b: Sequence[bool]) -> dict:
    """Exact (binomial) two-sided McNemar test for paired pass/fail outcomes.

    b01 = items failed by ``a`` and passed by ``b`` (fixes),
    b10 = items passed by ``a`` and failed by ``b`` (regressions).
    Under H0 the discordant pairs split 50/50, so
    p = min(1, 2 * P[X <= min(b01, b10)]) with X ~ Binomial(b01 + b10, 0.5).
    p_value is 1.0 when there are no discordant pairs.
    """
    if len(a) != len(b):
        raise ValueError("a and b must have the same length (paired items)")
    b01 = sum(1 for x, y in zip(a, b) if not x and y)
    b10 = sum(1 for x, y in zip(a, b) if x and not y)
    n = b01 + b10
    if n == 0:
        p_value = 1.0
    else:
        k = min(b01, b10)
        tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
        p_value = min(1.0, 2.0 * tail)
    return {"b01": b01, "b10": b10, "p_value": p_value}


# ── Agreement between raters (e.g. judge vs human) ───────────────────────────

def raw_agreement(x: Sequence[Hashable], y: Sequence[Hashable]) -> float:
    """Fraction of items on which both raters gave the same label."""
    if len(x) != len(y):
        raise ValueError("x and y must have the same length")
    if not x:
        raise ValueError("raw_agreement requires at least one item")
    return sum(1 for i, j in zip(x, y) if i == j) / len(x)


def cohen_kappa(x: Sequence[Hashable], y: Sequence[Hashable]) -> float | None:
    """Cohen's kappa for two raters over categorical labels.

    Returns None when kappa is undefined: no items, or expected chance
    agreement equals 1 (e.g. both raters always use the same single label).
    """
    if len(x) != len(y):
        raise ValueError("x and y must have the same length")
    n = len(x)
    if n == 0:
        return None
    po = raw_agreement(x, y)
    cx, cy = Counter(x), Counter(y)
    pe = sum(cx[label] * cy[label] for label in set(cx) | set(cy)) / (n * n)
    if math.isclose(pe, 1.0):
        return None
    return (po - pe) / (1 - pe)


def confusion_matrix(truth: Sequence[bool], pred: Sequence[bool]) -> dict:
    """Confusion counts with the positive class = FAIL (passed is False).

    ``truth`` is ground-truth pass/fail (e.g. human), ``pred`` the predicted
    pass/fail (e.g. LLM judge).
      tp: truly failing, predicted fail   fp: truly passing, predicted fail
      fn: truly failing, predicted pass   tn: truly passing, predicted pass
    """
    if len(truth) != len(pred):
        raise ValueError("truth and pred must have the same length")
    cm = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    for t, p in zip(truth, pred):
        t_fail, p_fail = not t, not p
        if t_fail and p_fail:
            cm["tp"] += 1
        elif p_fail:
            cm["fp"] += 1
        elif t_fail:
            cm["fn"] += 1
        else:
            cm["tn"] += 1
    return cm


def precision_recall_fail(
    truth: Sequence[bool], pred: Sequence[bool]
) -> tuple[float | None, float | None]:
    """(precision, recall) for catching FAILs; None where the denominator is 0."""
    cm = confusion_matrix(truth, pred)
    pred_pos = cm["tp"] + cm["fp"]
    true_pos = cm["tp"] + cm["fn"]
    precision = cm["tp"] / pred_pos if pred_pos else None
    recall = cm["tp"] / true_pos if true_pos else None
    return (precision, recall)


# ── Latency ──────────────────────────────────────────────────────────────────

def percentile(values: Iterable[float], q: float) -> float:
    """q-th percentile (q in [0, 100]) with linear interpolation.

    Matches numpy's default and ``statistics.quantiles(method='inclusive')``:
    position = (n - 1) * q / 100 in the sorted data.
    """
    data = sorted(float(v) for v in values)
    if not data:
        raise ValueError("percentile requires at least one value")
    if not 0 <= q <= 100:
        raise ValueError(f"q must be in [0, 100], got {q}")
    pos = (len(data) - 1) * q / 100.0
    lo = math.floor(pos)
    hi = min(lo + 1, len(data) - 1)
    frac = pos - lo
    return data[lo] + (data[hi] - data[lo]) * frac


def latency_summary(ms_list: Iterable[float | None]) -> dict:
    """{p50, p95, mean, n} over latencies, ignoring None entries.

    With no usable values, returns n=0 and None for the statistics.
    """
    vals = [float(v) for v in ms_list if v is not None]
    if not vals:
        return {"p50": None, "p95": None, "mean": None, "n": 0}
    return {
        "p50": percentile(vals, 50),
        "p95": percentile(vals, 95),
        "mean": _mean(vals),
        "n": len(vals),
    }


# ── Per-slice breakdown ──────────────────────────────────────────────────────

def row_passed(row: dict) -> bool:
    """Pass/fail of a result row (``row["score_result"]["passed"]``), default False."""
    return bool((row.get("score_result") or {}).get("passed", False))


def row_slice(row: dict) -> str:
    """Slice name of a result row, falling back to "all" for older files."""
    return row.get("slice") or "all"


def is_empty_answer(row: dict) -> bool:
    """True when the model answered but the visible answer is blank (model errors excluded)."""
    actual = row.get("actual")
    return (row.get("error_kind") != "model_error" and isinstance(actual, str)
            and actual.strip() == "")


def answer_health(rows: Iterable[dict]) -> dict:
    """Counts of empty answers and answers that hit the token limit (finish_reason "length").

    `hit_token_limit` is None when no answered row recorded a finish_reason.
    """
    answered = [r for r in rows if r.get("error_kind") != "model_error" and r.get("actual") is not None]
    empty = [r for r in answered if is_empty_answer(r)]
    with_reason = [r for r in answered if r.get("finish_reason") is not None]
    by_slice: dict[str, int] = defaultdict(int)
    for r in empty:
        by_slice[row_slice(r)] += 1
    return {
        "answered": len(answered),
        "empty": len(empty),
        "finish_reason_rows": len(with_reason),
        "hit_token_limit": sum(r["finish_reason"] == "length" for r in with_reason) if with_reason else None,
        "empty_by_slice": dict(sorted(by_slice.items())),
    }


def slice_breakdown(results: Iterable[dict]) -> dict:
    """{slice: {n, passed, pass_rate, ci_lo, ci_hi}} with Wilson 95% CIs."""
    groups: dict[str, list[bool]] = defaultdict(list)
    for row in results:
        groups[row_slice(row)].append(row_passed(row))
    out = {}
    for name in sorted(groups):
        flags = groups[name]
        k, n = sum(flags), len(flags)
        lo, hi = wilson_ci(k, n)
        out[name] = {"n": n, "passed": k, "pass_rate": k / n, "ci_lo": lo, "ci_hi": hi}
    return out
