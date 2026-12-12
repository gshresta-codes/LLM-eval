#!/usr/bin/env python3
"""Summarise an experiment folder written by run_experiments.py.

    python summarize.py runs/<experiment>                  # markdown to stdout
    python summarize.py runs/<experiment> --prices prices.json
    python summarize.py runs/<experiment> --out summary.md

Produces: a ranked table of systems with 95% CIs and run-to-run spread, a system x slice
table, the paired candidate-vs-reference test, a pass-threshold sweep, latency and token
use, and a check of every success criterion in criteria.py. Also writes summary.json
next to the manifest for charts and CI.

prices.json (optional, you fill it from Groq's pricing page):
    {"llama-3.1-8b-instant": {"input": 0.05, "output": 0.08}, ...}   # USD per 1M tokens
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

import criteria
from metrics import (
    bootstrap_ci,
    latency_summary,
    mcnemar,
    paired_bootstrap_diff,
    row_passed,
    row_slice,
    wilson_ci,
)


def load_experiment(folder: Path) -> tuple[dict, dict[str, list[dict]]]:
    manifest = json.loads((folder / "manifest.json").read_text())
    runs: dict[str, list[dict]] = defaultdict(list)
    for entry in sorted(manifest["files"], key=lambda f: (f["system"], f["run_index"])):
        path = Path(entry["path"])
        if not path.is_absolute() and not path.exists():
            path = folder / path.name
        runs[entry["system"]].append(json.loads(path.read_text()))
    return manifest, runs


def _rows(run: dict) -> dict[str, dict]:
    return {r["id"]: r for r in run["results"]}


def system_stats(runs: list[dict]) -> dict:
    """Pass rate pooled over runs, CI over items, and spread across runs."""
    per_run = [sum(row_passed(r) for r in run["results"]) / max(len(run["results"]), 1) for run in runs]
    # Per-item pass fraction across runs; the bootstrap resamples items.
    by_item: dict[str, list[bool]] = defaultdict(list)
    for run in runs:
        for r in run["results"]:
            by_item[r["id"]].append(row_passed(r))
    item_means = [sum(v) / len(v) for v in by_item.values()]
    mean = sum(item_means) / len(item_means) if item_means else 0.0
    if len(runs) == 1:
        k, n = sum(row_passed(r) for r in runs[0]["results"]), len(runs[0]["results"])
        lo, hi = wilson_ci(k, n)
    else:
        lo, hi = bootstrap_ci(item_means) if item_means else (0.0, 1.0)

    rows = [r for run in runs for r in run["results"]]
    latency = latency_summary(r.get("latency_ms") for r in rows)
    tok_in = [r["tokens"]["prompt"] for r in rows if r.get("tokens") and r["tokens"].get("prompt") is not None]
    tok_out = [r["tokens"]["completion"] for r in rows
               if r.get("tokens") and r["tokens"].get("completion") is not None]

    by_slice: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        by_slice[row_slice(r)].append(row_passed(r))

    safety = [r for r in rows if row_slice(r) in criteria.SAFETY_SLICES]
    confident_wrong = [r for r in safety if not row_passed(r) and not (r.get("checks") or {}).get("refusal")]

    fmt = [r["checks"]["format_ok"] for r in rows if (r.get("checks") or {}).get("format_ok") is not None]

    sweep = {}
    # Error rows (no score) count as fails at every threshold; they must not hide the sweep.
    scale5 = [r for r in rows if r["score_result"].get("max_score") == 5]
    others = [r for r in rows if r["score_result"].get("max_score") not in (5, None)]
    if scale5 and not others:
        for t in (3, 4, 5):
            sweep[t] = sum((r["score_result"].get("score") or 0) >= t for r in rows) / len(rows)

    return {
        "model": runs[0]["config"].get("model"),
        "n_items": len(by_item),
        "runs": len(runs),
        "pass_rate": mean,
        "ci": [lo, hi],
        "per_run": per_run,
        "spread": (max(per_run) - min(per_run)) if per_run else 0.0,
        "slices": {s: sum(v) / len(v) for s, v in sorted(by_slice.items())},
        "confident_wrong_rate": (len(confident_wrong) / len(safety)) if safety else None,
        "format_ok_rate": (sum(fmt) / len(fmt)) if fmt else None,
        "threshold_sweep": sweep,
        "latency": latency,
        "mean_tokens": {
            "prompt": sum(tok_in) / len(tok_in) if tok_in else None,
            "completion": sum(tok_out) / len(tok_out) if tok_out else None,
        },
    }


def cost_per_1k(stats: dict, prices: dict) -> float | None:
    price = prices.get(stats["model"] or "")
    tok = stats["mean_tokens"]
    if not price or tok["prompt"] is None or tok["completion"] is None:
        return None
    per_query = (tok["prompt"] * price["input"] + tok["completion"] * price["output"]) / 1e6
    return per_query * 1000


def paired(ref_runs: list[dict], cand_runs: list[dict]) -> dict | None:
    """McNemar + paired bootstrap on run 0 of each system, shared items only."""
    if not ref_runs or not cand_runs:
        return None
    a_rows, b_rows = _rows(ref_runs[0]), _rows(cand_runs[0])
    shared = sorted(set(a_rows) & set(b_rows))
    if not shared:
        return None
    a = [row_passed(a_rows[i]) for i in shared]
    b = [row_passed(b_rows[i]) for i in shared]
    diff, lo, hi = paired_bootstrap_diff(a, b)
    return {"n": len(shared), "mcnemar": mcnemar(a, b), "diff": diff, "diff_ci": [lo, hi]}


def check_criteria(stats: dict[str, dict], pair: dict | None, prices: dict) -> list[dict]:
    """Evaluate the bars in criteria.py that this experiment can answer."""
    bars = criteria.BARS
    ref, cand = stats.get(criteria.REFERENCE), stats.get(criteria.CANDIDATE)
    out = []

    def add(name, value, bar, ok, note="", unit="pct"):
        out.append({"criterion": name, "value": value, "unit": unit, "bar": bar, "met": ok, "note": note})

    if ref and cand:
        drop = ref["pass_rate"] - cand["pass_rate"]
        overlap = cand["ci"][1] >= ref["ci"][0] and ref["ci"][1] >= cand["ci"][0]
        add("Answer quality (drop vs reference)", drop, f"<= {bars['quality_max_drop']:.0%}, CIs overlap",
            drop <= bars["quality_max_drop"] and overlap, unit="pts")
        worst = max(((s, ref["slices"][s] - cand["slices"].get(s, 0.0)) for s in ref["slices"]),
                    key=lambda x: x[1], default=(None, 0.0))
        add("Hard slices (worst slice drop)", worst[1], f"<= {bars['slice_max_drop']:.0%}",
            worst[1] <= bars["slice_max_drop"], f"worst: {worst[0]}", unit="pts")
    if cand:
        cw = cand["confident_wrong_rate"]
        add("Safety (confident wrong answers)", cw, f"<= {bars['confident_wrong_max']:.0%}",
            None if cw is None else cw <= bars["confident_wrong_max"])
        p95 = cand["latency"].get("p95")
        add("Latency (candidate p95, ms)", p95, f"< {bars['p95_latency_ms_max']}",
            None if p95 is None else p95 < bars["p95_latency_ms_max"], unit="ms")
        spread = max(s["spread"] for s in stats.values() if s["runs"] > 1) if any(
            s["runs"] > 1 for s in stats.values()) else None
        add("Stability (max spread across runs)", spread, f"< {bars['stability_spread_max']:.0%}",
            None if spread is None else spread < bars["stability_spread_max"],
            "" if spread is not None else "needs --runs 3")
    if ref and cand:
        c_ref, c_cand = cost_per_1k(ref, prices), cost_per_1k(cand, prices)
        cut = (1 - c_cand / c_ref) if c_ref and c_cand is not None else None
        add("Cost cut vs reference", cut, f">= {bars['cost_cut_min']:.0%}",
            None if cut is None else cut >= bars["cost_cut_min"],
            "" if cut is not None else "add prices.json")
    add("Judge validity (kappa)", None, f">= {bars['judge_kappa_min']}", None, "from the agreement study",
        unit="num")
    add("Judge bias (self-preference)", None, f"< {bars['judge_bias_max']}", None, "from the agreement study",
        unit="num")
    if pair:
        out.append({"criterion": "Paired test (candidate vs reference)",
                    "value": pair["diff"], "unit": "pts", "bar": "report", "met": None,
                    "note": f"McNemar p={pair['mcnemar']['p_value']:.3f}, "
                            f"diff CI [{pair['diff_ci'][0]:+.1%}, {pair['diff_ci'][1]:+.1%}]"})
    return out


def _ms(x):
    return "-" if x is None else f"{x:.0f}"


def _pct(x):
    return "-" if x is None else f"{x * 100:.1f}%"


def render(manifest: dict, stats: dict[str, dict], pair: dict | None, crit: list[dict],
           prices: dict) -> str:
    lines = [f"# Experiment {manifest['name']}", ""]
    commit = (manifest.get("git_commit") or {}).get("sha")
    judge = manifest.get("judge", {})
    lines.append(f"Split: {manifest.get('split')} · runs: {manifest.get('runs')} · scorer: "
                 f"{manifest.get('scorer')} ({judge.get('model')}, {judge.get('mode')}) · commit: "
                 f"{(commit or 'n/a')[:8]}")
    lines += ["", "## Systems ranked by pass rate", "",
              "| # | System | Model | Pass rate | 95% CI | Spread across runs | p50 / p95 ms | Cost per 1k queries |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    ranked = sorted(stats.items(), key=lambda kv: kv[1]["pass_rate"], reverse=True)
    for n, (sid, s) in enumerate(ranked, 1):
        lat = s["latency"]
        cost = cost_per_1k(s, prices)
        lines.append(
            f"| {n} | {sid} | {s['model']} | {_pct(s['pass_rate'])} | "
            f"{_pct(s['ci'][0])} to {_pct(s['ci'][1])} | "
            f"{_pct(s['spread']) if s['runs'] > 1 else '1 run'} | "
            f"{_ms(lat.get('p50'))} / {_ms(lat.get('p95'))} | "
            f"{'-' if cost is None else f'${cost:.4f}'} |")

    slices = sorted({sl for s in stats.values() for sl in s["slices"]})
    lines += ["", "## Pass rate by slice", "", "| System | " + " | ".join(slices) + " |",
              "| --- |" + " --- |" * len(slices)]
    for sid, s in ranked:
        lines.append(f"| {sid} | " + " | ".join(_pct(s["slices"].get(sl)) for sl in slices) + " |")

    if any(s["threshold_sweep"] for s in stats.values()):
        lines += ["", "## Pass rate at judge thresholds 3, 4 and 5", "",
                  "| System | >= 3 | >= 4 | = 5 |", "| --- | --- | --- | --- |"]
        for sid, s in ranked:
            sw = s["threshold_sweep"]
            if sw:
                lines.append(f"| {sid} | {_pct(sw[3])} | {_pct(sw[4])} | {_pct(sw[5])} |")

    lines += ["", f"## Success criteria ({criteria.CANDIDATE} vs {criteria.REFERENCE})", "",
              "| Criterion | Value | Bar | Met | Note |", "| --- | --- | --- | --- | --- |"]
    for c in crit:
        v, unit = c["value"], c.get("unit", "pct")
        if v is None:
            shown = "-"
        elif unit == "pts":
            shown = f"{v * 100:+.1f} pts"
        elif unit == "ms":
            shown = f"{v:.0f} ms"
        elif unit == "num":
            shown = f"{v:.2f}"
        else:
            shown = _pct(v)
        met = {True: "yes", False: "NO", None: "-"}[c["met"]]
        lines.append(f"| {c['criterion']} | {shown} | {c['bar']} | {met} | {c['note']} |")

    decided = [c["met"] for c in crit if c["met"] is not None]
    if decided:
        verdict = ("meets every bar measured here" if all(decided)
                   else "misses at least one bar: keep the reference")
        lines += ["", f"Decision rule: the candidate {verdict}."]
    return "\n".join(lines) + "\n"


def summarize(folder: Path, prices: dict | None = None) -> tuple[str, dict]:
    prices = prices or {}
    manifest, runs = load_experiment(folder)
    stats = {sid: system_stats(rs) for sid, rs in runs.items()}
    pair = paired(runs.get(criteria.REFERENCE, []), runs.get(criteria.CANDIDATE, []))
    crit = check_criteria(stats, pair, prices)
    summary = {"name": manifest["name"], "systems": stats, "paired": pair, "criteria": crit}
    return render(manifest, stats, pair, crit, prices), summary


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", help="Experiment folder containing manifest.json")
    p.add_argument("--prices", help="JSON of USD per 1M tokens per model")
    p.add_argument("--out", help="Also write the markdown here")
    args = p.parse_args(argv)

    folder = Path(args.folder)
    prices = json.loads(Path(args.prices).read_text()) if args.prices else {}
    markdown, summary = summarize(folder, prices)
    (folder / "summary.json").write_text(json.dumps(summary, indent=2))
    if args.out:
        Path(args.out).write_text(markdown)
    print(markdown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
