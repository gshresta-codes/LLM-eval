#!/usr/bin/env python3
"""
compare.py - Side-by-side comparison of two result files (baseline vs new).

Usage:
    python3 compare.py BASE.json NEW.json
    python3 compare.py BASE.json NEW.json --markdown >> "$GITHUB_STEP_SUMMARY"
    python3 compare.py BASE.json NEW.json --fail-on-regression --noise-band 0.03 \\
        --must-pass q001 q004 --must-pass-from dataset.json

Exit codes: 0 = OK, 1 = regression gate failed (only with
--fail-on-regression), 2 = usage error (argparse).

The gate fails when
  * new pass rate < base pass rate - noise_band, or
  * a must-pass id passed in the baseline and fails (or is missing) in the new run.

Result files may be in the current format (run_name, config, slice, ...) or
the older one (model/scorer, no slice); missing fields are tolerated.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from metrics import mcnemar, row_passed, row_slice, wilson_ci

DEFAULT_NOISE_BAND = 0.03
_EPS = 1e-12


# ── Core comparison ──────────────────────────────────────────────────────────

def within_noise(delta: float, noise_band: float) -> bool:
    """True if |delta| is within the noise band (inclusive)."""
    return abs(delta) <= noise_band + _EPS


def run_label(data: dict, fallback: str = "") -> str:
    """Human-readable name of a run: run_name, else model/scorer, else fallback."""
    if data.get("run_name"):
        return str(data["run_name"])
    parts = [str(data[k]) for k in ("model", "scorer") if data.get(k)]
    return " / ".join(parts) or fallback or "unnamed"


def _summary(flags: list[bool]) -> dict:
    k, n = sum(flags), len(flags)
    lo, hi = wilson_ci(k, n)
    return {"n": n, "passed": k, "pass_rate": (k / n) if n else 0.0, "ci_lo": lo, "ci_hi": hi}


def _index(data: dict) -> dict[str, dict]:
    """Map id -> row. If an id appears twice, the last row wins."""
    return {str(r.get("id")): r for r in data.get("results", [])}


def compare(base: dict, new: dict) -> dict:
    """Compare two result dicts.

    Returns:
      base / new     : {label, n, passed, pass_rate, ci_lo, ci_hi} over ALL rows of each file
      delta          : new.pass_rate - base.pass_rate
      shared         : number of ids present in both files
      mcnemar        : exact McNemar on shared ids (b01 = fixes, b10 = regressions)
      slices         : {slice: {"base": summary|None, "new": summary|None, "delta": float|None}}
      regressions    : shared ids that passed in base and fail in new (sorted)
      fixes          : shared ids that failed in base and pass in new (sorted)
      only_in_base / only_in_new : ids present in just one file (sorted)
    """
    base_rows, new_rows = _index(base), _index(new)
    base_sum = _summary([row_passed(r) for r in base_rows.values()])
    new_sum = _summary([row_passed(r) for r in new_rows.values()])
    base_sum["label"] = run_label(base, "base")
    new_sum["label"] = run_label(new, "new")

    shared = sorted(set(base_rows) & set(new_rows))
    a = [row_passed(base_rows[i]) for i in shared]
    b = [row_passed(new_rows[i]) for i in shared]

    regressions = [i for i, x, y in zip(shared, a, b) if x and not y]
    fixes = [i for i, x, y in zip(shared, a, b) if not x and y]

    # Per-slice: group each file by its own slice labels. Old files without
    # slices land in "all".
    def by_slice(rows: dict[str, dict]) -> dict[str, list[bool]]:
        groups: dict[str, list[bool]] = {}
        for r in rows.values():
            groups.setdefault(row_slice(r), []).append(row_passed(r))
        return groups

    bs, ns = by_slice(base_rows), by_slice(new_rows)
    slices = {}
    for name in sorted(set(bs) | set(ns)):
        sb = _summary(bs[name]) if name in bs else None
        sn = _summary(ns[name]) if name in ns else None
        delta = (sn["pass_rate"] - sb["pass_rate"]) if sb and sn else None
        slices[name] = {"base": sb, "new": sn, "delta": delta}

    return {
        "base": base_sum,
        "new": new_sum,
        "delta": new_sum["pass_rate"] - base_sum["pass_rate"],
        "shared": len(shared),
        "mcnemar": mcnemar(a, b),
        "slices": slices,
        "regressions": regressions,
        "fixes": fixes,
        "only_in_base": sorted(set(base_rows) - set(new_rows)),
        "only_in_new": sorted(set(new_rows) - set(base_rows)),
    }


def must_pass_violations(base: dict, new: dict, must_pass: list[str]) -> list[str]:
    """Must-pass ids that passed in base but fail or are missing in new."""
    base_rows, new_rows = _index(base), _index(new)
    bad = []
    for i in must_pass:
        if i in base_rows and row_passed(base_rows[i]):
            if i not in new_rows or not row_passed(new_rows[i]):
                bad.append(i)
    return bad


def gate(result: dict, noise_band: float, must_pass_bad: list[str]) -> list[str]:
    """Reasons the regression gate fails (empty list means pass)."""
    reasons = []
    floor = result["base"]["pass_rate"] - noise_band
    if result["new"]["pass_rate"] < floor - _EPS:
        reasons.append(
            f"pass rate dropped {_pct(result['base']['pass_rate'])} -> "
            f"{_pct(result['new']['pass_rate'])} (more than noise band {_pct(noise_band)})"
        )
    if must_pass_bad:
        reasons.append("must-pass item(s) regressed: " + ", ".join(must_pass_bad))
    return reasons


def load_must_pass_ids(dataset_path: str) -> list[str]:
    """Ids of dataset items marked "must_pass": true.

    Accepts a top-level list of items or a dict with an "items" list.
    """
    data = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    items = data.get("items", []) if isinstance(data, dict) else data
    return [str(it["id"]) for it in items if isinstance(it, dict) and it.get("must_pass")]


# ── Rendering ────────────────────────────────────────────────────────────────

def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:.1f}%"


def _signed_pct(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:+.1f}pp"


def _ci(s: dict | None) -> str:
    return "-" if s is None else f"[{_pct(s['ci_lo'])}, {_pct(s['ci_hi'])}]"


def _frac(s: dict | None) -> str:
    return "-" if s is None else f"{s['passed']}/{s['n']}"


def _id_list(ids: list[str]) -> str:
    return ", ".join(ids) if ids else "none"


def render_text(result: dict, noise_band: float, reasons: list[str] | None = None) -> str:
    b, n, m = result["base"], result["new"], result["mcnemar"]
    noise = "within noise" if within_noise(result["delta"], noise_band) else "outside noise"
    lines = [
        f"Baseline : {b['label']}",
        f"New      : {n['label']}",
        "",
        f"{'':<10}{'passed':>10}{'pass rate':>11}   95% CI (Wilson)",
        f"{'base':<10}{_frac(b):>10}{_pct(b['pass_rate']):>11}   {_ci(b)}",
        f"{'new':<10}{_frac(n):>10}{_pct(n['pass_rate']):>11}   {_ci(n)}",
        f"{'delta':<10}{'':>10}{_signed_pct(result['delta']):>11}   ({noise}, band {_pct(noise_band)})",
        "",
        f"Paired McNemar on {result['shared']} shared items: "
        f"fixes={m['b01']} regressions={m['b10']} p={m['p_value']:.4f}",
        "",
        f"{'slice':<20}{'base':>10}{'new':>10}{'delta':>10}",
    ]
    for name, s in result["slices"].items():
        lines.append(
            f"{name:<20}{_frac(s['base']):>10}{_frac(s['new']):>10}{_signed_pct(s['delta']):>10}"
        )
    lines += [
        "",
        f"Regressions (pass -> fail): {_id_list(result['regressions'])}",
        f"Fixes       (fail -> pass): {_id_list(result['fixes'])}",
    ]
    if result["only_in_base"]:
        lines.append(f"Only in base: {_id_list(result['only_in_base'])}")
    if result["only_in_new"]:
        lines.append(f"Only in new : {_id_list(result['only_in_new'])}")
    if reasons is not None:
        lines.append("")
        lines.append("Gate: FAIL - " + "; ".join(reasons) if reasons else "Gate: PASS")
    return "\n".join(lines)


def render_markdown(result: dict, noise_band: float, reasons: list[str] | None = None) -> str:
    b, n, m = result["base"], result["new"], result["mcnemar"]
    noise = "within noise" if within_noise(result["delta"], noise_band) else "**outside noise**"
    lines = [
        "## Eval comparison",
        "",
        f"Baseline: `{b['label']}` vs new: `{n['label']}`",
        "",
        "| run | passed | pass rate | 95% CI (Wilson) |",
        "|---|---:|---:|---|",
        f"| base | {_frac(b)} | {_pct(b['pass_rate'])} | {_ci(b)} |",
        f"| new | {_frac(n)} | {_pct(n['pass_rate'])} | {_ci(n)} |",
        f"| delta | | {_signed_pct(result['delta'])} | {noise} (band {_pct(noise_band)}) |",
        "",
        f"Paired exact McNemar on {result['shared']} shared items: "
        f"{m['b01']} fixes, {m['b10']} regressions, p = {m['p_value']:.4f}",
        "",
        "### By slice",
        "",
        "| slice | base | new | delta |",
        "|---|---:|---:|---:|",
    ]
    for name, s in result["slices"].items():
        lines.append(
            f"| {name} | {_frac(s['base'])} | {_frac(s['new'])} | {_signed_pct(s['delta'])} |"
        )
    lines += [
        "",
        f"**Regressions (pass -> fail):** {_id_list(result['regressions'])}",
        "",
        f"**Fixes (fail -> pass):** {_id_list(result['fixes'])}",
    ]
    if result["only_in_base"]:
        lines += ["", f"Only in base: {_id_list(result['only_in_base'])}"]
    if result["only_in_new"]:
        lines += ["", f"Only in new: {_id_list(result['only_in_new'])}"]
    if reasons is not None:
        lines.append("")
        lines.append("**Gate: FAIL** - " + "; ".join(reasons) if reasons else "**Gate: PASS**")
    return "\n".join(lines) + "\n"


# ── CLI ──────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Compare two eval result files (baseline vs new).")
    p.add_argument("base", help="Baseline results JSON")
    p.add_argument("new", help="New results JSON")
    p.add_argument("--noise-band", type=float, default=DEFAULT_NOISE_BAND,
                   help=f"Allowed pass-rate drop before the gate fails (default {DEFAULT_NOISE_BAND})")
    p.add_argument("--must-pass", nargs="*", default=[], metavar="ID",
                   help="Item ids that must not regress")
    p.add_argument("--must-pass-from", metavar="DATASET.json",
                   help='Read must-pass ids from dataset items with "must_pass": true')
    p.add_argument("--fail-on-regression", action="store_true",
                   help="Exit 1 if the pass rate drops beyond the noise band or a must-pass id regresses")
    p.add_argument("--markdown", action="store_true",
                   help="Print GitHub-flavoured markdown (e.g. for $GITHUB_STEP_SUMMARY)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    base = json.loads(Path(args.base).read_text(encoding="utf-8"))
    new = json.loads(Path(args.new).read_text(encoding="utf-8"))
    result = compare(base, new)
    # Fall back to file names when the files carry no run metadata.
    if result["base"]["label"] == "base":
        result["base"]["label"] = Path(args.base).name
    if result["new"]["label"] == "new":
        result["new"]["label"] = Path(args.new).name

    must_pass = list(args.must_pass)
    if args.must_pass_from:
        must_pass += load_must_pass_ids(args.must_pass_from)
    must_pass = sorted(set(must_pass))

    reasons = None
    if args.fail_on_regression or must_pass:
        reasons = gate(result, args.noise_band, must_pass_violations(base, new, must_pass))

    render = render_markdown if args.markdown else render_text
    print(render(result, args.noise_band, reasons))

    if args.fail_on_regression and reasons:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
