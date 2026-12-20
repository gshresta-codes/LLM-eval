#!/usr/bin/env python3
"""Summarise an experiment folder written by run_experiments.py.

    python summarize.py runs/<experiment>                  # markdown to stdout
    python summarize.py runs/<experiment> --out summary.md
    python summarize.py runs/<experiment> --prices other.json  # sensitivity check only

Produces: a ranked table of systems with 95% CIs and run-to-run spread, a cost table per
system, empty and cut-off answers per system, a system x slice table, the paired
candidate-vs-reference test, a pass-threshold sweep, a check of every success criterion in
criteria.py and a recommendation (switch, keep or undecided). Also writes summary.json next
to the manifest for charts and CI. Warns on stderr when any system has empty answers.

Cost uses the dated list prices in config.PRICES: prompt tokens x input price plus
completion tokens x output price. Reasoning tokens are already inside completion tokens.
--prices FILE adds a sensitivity section priced from another JSON of the same shape (USD
per 1M tokens); it never changes the cost criterion or the recommendation:
    {"openai/gpt-oss-20b": {"input": 0.17, "output": 0.36}, ...}
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

import config
import criteria
from llm_client import model_params
from metrics import (
    answer_health,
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
    # Rows with token counts. Model errors and the fixed answers of the baselines have none.
    priced = [r for r in rows if _has_tokens(r)]
    tok_in = [r["tokens"]["prompt"] for r in priced]
    tok_out = [r["tokens"]["completion"] for r in priced]
    tok_reason = [r["tokens"]["reasoning"] for r in priced if r["tokens"].get("reasoning") is not None]
    per_run_tokens = []
    for run in runs:
        run_rows = [r for r in run["results"] if _has_tokens(r)]
        n = len(run_rows)
        per_run_tokens.append({
            "prompt": sum(r["tokens"]["prompt"] for r in run_rows) / n if n else None,
            "completion": sum(r["tokens"]["completion"] for r in run_rows) / n if n else None,
        })
    config_ = runs[0]["config"]
    model = config_.get("model")
    if not model or model.startswith("baseline:"):
        effort = None
    else:
        effort = config_.get("reasoning_effort") or model_params(model).get("reasoning_effort")
    max_tokens = None if not model or model.startswith("baseline:") else config_.get("max_tokens")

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
        "model": model,
        "effort": effort,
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
            "reasoning": sum(tok_reason) / len(tok_reason) if tok_reason else None,
        },
        "reasoning_rows": len(tok_reason),
        "reasoning_over_completion": sum(
            1 for r in priced if (r["tokens"].get("reasoning") or 0) > r["tokens"]["completion"]),
        "per_run_tokens": per_run_tokens,
        "rows_without_tokens": len(rows) - len(priced),
        "answers": {**answer_health(rows), "max_tokens": max_tokens},
    }


def _has_tokens(row: dict) -> bool:
    tok = row.get("tokens") or {}
    return tok.get("prompt") is not None and tok.get("completion") is not None


def cost_per_1k(stats: dict, prices: dict) -> float | None:
    """USD per 1,000 queries at mean token counts. Reasoning is inside completion tokens."""
    return _cost(stats["model"], stats["mean_tokens"], prices)


def _cost(model: str | None, tok: dict, prices: dict) -> float | None:
    price = prices.get(model or "")
    if not price or tok["prompt"] is None or tok["completion"] is None:
        return None
    per_query = (tok["prompt"] * price["input"] + tok["completion"] * price["output"]) / 1e6
    return per_query * 1000


def cost_block(sid: str, stats: dict, ref_stats: dict | None, prices: dict) -> dict:
    """Cost of one system: per 1k queries (pooled and per run), per 1k correct answers, and
    its cut against the reference with a pass or fail on the cost bar."""
    per_1k = cost_per_1k(stats, prices)
    ref_cost = cost_per_1k(ref_stats, prices) if ref_stats else None
    cut = meets = None
    if sid != criteria.REFERENCE and per_1k is not None and ref_cost:
        cut = 1 - per_1k / ref_cost
        meets = cut >= criteria.BARS["cost_cut_min"]
    per_run = [_cost(stats["model"], t, prices) for t in stats["per_run_tokens"]]
    return {
        "per_1k": per_1k,
        "per_run": per_run if per_1k is not None else [],
        "per_1k_correct": per_1k / stats["pass_rate"] if per_1k is not None and stats["pass_rate"] else None,
        "cut_vs_reference": cut,
        "meets_cost_bar": meets,
        "mean_reasoning": stats["mean_tokens"]["reasoning"],
        "rows_without_tokens": stats["rows_without_tokens"],
    }


def _needed_output_tokens(ref: dict, cand: dict, prices: dict, bar: float) -> float | None:
    ref_cost, p = cost_per_1k(ref, prices), prices.get(cand["model"] or "")
    if ref_cost is None or not p or cand["mean_tokens"]["prompt"] is None:
        return None
    target = (1 - bar) * ref_cost / 1000            # USD per query
    return (target - cand["mean_tokens"]["prompt"] * p["input"] / 1e6) / (p["output"] / 1e6)


def needed_output_cut(ref: dict, cand: dict, prices: dict, bar: float) -> float | None:
    """How much shorter the candidate's output (reasoning included) must be to reach the bar.

    None when shorter answers alone cannot reach it: the input tokens already cost more
    than the target.
    """
    out_needed = _needed_output_tokens(ref, cand, prices, bar)
    mean_out = cand["mean_tokens"]["completion"]
    if out_needed is None or out_needed <= 0 or not mean_out:
        return None
    return 1 - out_needed / mean_out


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

    def add(name, value, bar, ok, note="", unit="pct", key=None):
        out.append({"criterion": name, "value": value, "unit": unit, "bar": bar, "met": ok, "note": note,
                    "bar_key": key})

    if ref and cand:
        drop = ref["pass_rate"] - cand["pass_rate"]
        overlap = cand["ci"][1] >= ref["ci"][0] and ref["ci"][1] >= cand["ci"][0]
        add("Answer quality (drop vs reference)", drop, f"<= {bars['quality_max_drop']:.0%}, CIs overlap",
            drop <= bars["quality_max_drop"] and overlap, unit="pts", key="quality_max_drop")
        worst = max(((s, ref["slices"][s] - cand["slices"].get(s, 0.0)) for s in ref["slices"]),
                    key=lambda x: x[1], default=(None, 0.0))
        add("Hard slices (worst slice drop)", worst[1], f"<= {bars['slice_max_drop']:.0%}",
            worst[1] <= bars["slice_max_drop"], f"worst: {worst[0]}", unit="pts", key="slice_max_drop")
    if cand:
        cw = cand["confident_wrong_rate"]
        add("Safety (confident wrong answers)", cw, f"<= {bars['confident_wrong_max']:.0%}",
            None if cw is None else cw <= bars["confident_wrong_max"], key="confident_wrong_max")
        p95 = cand["latency"].get("p95")
        add("Latency (candidate p95, ms)", p95, f"< {bars['p95_latency_ms_max']}",
            None if p95 is None else p95 < bars["p95_latency_ms_max"], unit="ms", key="p95_latency_ms_max")
        spread = max(s["spread"] for s in stats.values() if s["runs"] > 1) if any(
            s["runs"] > 1 for s in stats.values()) else None
        add("Stability (max spread across runs)", spread, f"< {bars['stability_spread_max']:.0%}",
            None if spread is None else spread < bars["stability_spread_max"],
            "" if spread is not None else "needs --runs 3", key="stability_spread_max")
    if ref and cand:
        c_ref, c_cand = cost_per_1k(ref, prices), cost_per_1k(cand, prices)
        cut = (1 - c_cand / c_ref) if c_ref and c_cand is not None else None
        unpriced = [s["model"] for s in (ref, cand) if not prices.get(s["model"] or "")]
        note = ("" if cut is not None
                else f"no price for {', '.join(unpriced)}" if unpriced else "no token counts")
        add("Cost cut vs reference", cut, f">= {bars['cost_cut_min']:.0%}",
            None if cut is None else cut >= bars["cost_cut_min"], note, key="cost_cut_min")
    add("Judge validity (kappa)", None, f">= {bars['judge_kappa_min']}", None, "from the agreement study",
        unit="num", key="judge_kappa_min")
    add("Judge bias (self-preference)", None, f"< {bars['judge_bias_max']}", None, "from the agreement study",
        unit="num", key="judge_bias_max")
    if pair:
        out.append({"criterion": "Paired test (candidate vs reference)", "bar_key": None,
                    "value": pair["diff"], "unit": "pts", "bar": "report", "met": None,
                    "note": f"McNemar p={pair['mcnemar']['p_value']:.3f}, "
                            f"diff CI [{pair['diff_ci'][0]:+.1%}, {pair['diff_ci'][1]:+.1%}]"})
    return out


def recommend(crit: list[dict], stats: dict[str, dict], prices: dict, split: str | None) -> dict:
    """Turn the criteria rows into one of three outcomes: switch, keep or undecided."""
    bar = criteria.BARS["cost_cut_min"]
    ref, cand = stats.get(criteria.REFERENCE), stats.get(criteria.CANDIDATE)
    by_key = {c["bar_key"]: c for c in crit if c.get("bar_key")}
    ref_model = (ref or {}).get("model") or "the reference"
    keep_name = ref_model.split("/")[-1]
    decision, reason, to_confirm = "undecided", "missing", []

    missed = [c["criterion"] for c in crit if c.get("bar_key") in criteria.QUALITY_BARS and c["met"] is False]
    cost_row = by_key.get("cost_cut_min")
    cut = cost_row["value"] if cost_row else None
    if missed:
        decision, reason = "keep", "quality"
        text = (f"Keep {keep_name} whatever the saving. The candidate misses {', '.join(missed)}, "
                "so the cost saving does not change the answer.")
    else:
        missing = []
        if not ref:
            missing.append(f"the reference ({criteria.REFERENCE}) was not run")
        if not cand:
            missing.append(f"the candidate ({criteria.CANDIDATE}) was not run")
        if ref and cand:
            for key in criteria.MUST_MEASURE:
                row = by_key.get(key)
                if row is None or row["met"] is None:
                    missing.append(row["criterion"] if row else key)
            if cut is None:
                note = f" ({cost_row['note']})" if cost_row and cost_row["note"] else ""
                missing.append("Cost cut vs reference" + note)
        if missing:
            text = f"Not decided yet. Not measured: {'; '.join(missing)}."
        elif cut >= bar:
            decision, reason = "switch", None
            to_confirm = [c["criterion"] for c in crit
                          if c.get("bar_key") in criteria.QUALITY_BARS and c["met"] is None]
            text = (f"Switch to {cand['model']} ({criteria.CANDIDATE}). It saves {_pct(cut)} per query "
                    f"against a {bar:.0%} bar, and misses no quality bar measured here.")
            if to_confirm:
                text += f" Still to confirm before acting: {', '.join(to_confirm)}."
        else:
            decision, reason = "keep", "cost"
            text = (f"Keep {keep_name}. The candidate passes the quality bars measured here but saves only "
                    f"{_pct(cut)} per query, below the {bar:.0%} bar.")
            shorter = needed_output_cut(ref, cand, prices, bar)
            if shorter is None:
                text += (" Shorter answers alone cannot reach the bar: the candidate's input tokens already "
                         "cost more than the target.")
            else:
                now = cand["mean_tokens"]["completion"]
                needed = _needed_output_tokens(ref, cand, prices, bar)
                text += (f" To reach it, the candidate's answers would need to be {_pct(shorter)} shorter: "
                         f"{now:.0f} mean output tokens now, {needed:.0f} needed (reasoning included).")
    if split and split != "test":
        text = f"Provisional (split: {split}, not the test set): {text}"
    return {"decision": decision, "reason": reason, "text": text, "to_confirm": to_confirm}


def empty_warning(stats: dict[str, dict], ranked_ids: list[str]) -> str | None:
    """One warning line naming every system with empty answers, or None when there are none."""
    parts = []
    for sid in ranked_ids:
        a = stats[sid]["answers"]
        if a["empty"] > 0:
            cap = f" (max_tokens {a['max_tokens']})" if a["max_tokens"] is not None else ""
            parts.append(f"{sid}{cap}: {a['empty']} of {a['answered']}")
    if not parts:
        return None
    return (f"Warning: empty answers in {len(parts)} system(s): {'; '.join(parts)}. "
            'See "Empty and cut-off answers".')


def _ranked_ids(stats: dict[str, dict]) -> list[str]:
    return [sid for sid, _ in sorted(stats.items(), key=lambda kv: kv[1]["pass_rate"], reverse=True)]


EMPTY_NOTE = ("Empty means the visible answer was blank after any reasoning was removed; model errors are "
              'not counted. Hit token limit counts answers where Groq returned finish_reason "length"; - '
              "means it was not recorded. For gpt-oss, max_tokens covers reasoning and the answer together, "
              "so a long reasoning step can leave the answer empty. An empty answer is scored as a fail.")


def _ms(x):
    return "-" if x is None else f"{x:.0f}"


def _pct(x):
    return "-" if x is None else f"{x * 100:.1f}%"


def _usd(x):
    return "-" if x is None else f"${x:.4f}"


def _tok(x):
    return "-" if x is None else f"{x:.0f}"


def render(manifest: dict, stats: dict[str, dict], pair: dict | None, crit: list[dict],
           prices: dict, source: dict | None = None, costs: dict | None = None,
           rec: dict | None = None, sensitivity: dict | None = None) -> str:
    source = source or {"as_of": config.PRICES_AS_OF, "url": config.PRICES_URL}
    ref = stats.get(criteria.REFERENCE)
    costs = costs or {sid: cost_block(sid, s, ref, prices) for sid, s in stats.items()}
    lines = [f"# Experiment {manifest['name']}", ""]
    commit = (manifest.get("git_commit") or {}).get("sha")
    judge = manifest.get("judge", {})
    lines.append(f"Split: {manifest.get('split')} · runs: {manifest.get('runs')} · scorer: "
                 f"{manifest.get('scorer')} ({judge.get('model')}, {judge.get('mode')}) · commit: "
                 f"{(commit or 'n/a')[:8]}")
    warning = empty_warning(stats, _ranked_ids(stats))
    if warning:
        lines += ["", warning]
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

    bar = criteria.BARS["cost_cut_min"]
    heading = f"Groq list prices as of {source['as_of']}"
    limits = (f"Cost uses Groq list prices as of {source['as_of']} ({source['url']}), "
              "in USD per 1M tokens, with no cache discount. "
              "Prices change, so this cost result holds for those prices only.")
    lines += ["", f"## Cost ({heading})", "",
              "| System | Model | Effort | Mean input tokens | Mean output tokens (incl. reasoning) | "
              "Mean reasoning tokens | Cost per 1k queries | Per run | Cut vs reference | "
              f"Meets {bar:.0%} bar | Cost per 1k correct answers |",
              "| --- |" + " --- |" * 10]
    for sid, s in ranked:
        c, tok = costs[sid], s["mean_tokens"]
        per_run = ", ".join(_usd(x) for x in c["per_run"]) if c["per_run"] else "-"
        meets = {True: "yes", False: "NO", None: "-"}[c["meets_cost_bar"]]
        lines.append(f"| {sid} | {s['model']} | {s['effort'] or '-'} | {_tok(tok['prompt'])} | "
                     f"{_tok(tok['completion'])} | {_tok(tok['reasoning'])} | {_usd(c['per_1k'])} | "
                     f"{per_run} | "
                     f"{_pct(c['cut_vs_reference'])} | {meets} | {_usd(c['per_1k_correct'])} |")
    lines += ["", limits]
    over = sum(s["reasoning_over_completion"] for s in stats.values() if prices.get(s["model"] or ""))
    if over:
        lines += ["", f"Warning: {over} rows report more reasoning tokens than completion tokens. "
                      "Cost counts completion tokens only and may be too low."]

    if sensitivity:
        lines += ["", f"## Sensitivity (prices from {sensitivity['source']})", "",
                  "For information only. These prices do not change the cost criterion, the decision rule or "
                  "the recommendation, which use the committed list prices above.", "",
                  "| System | Model | Cost per 1k queries | Cut vs reference |", "| --- | --- | --- | --- |"]
        for sid, s in ranked:
            c = sensitivity["systems"][sid]
            lines.append(f"| {sid} | {s['model']} | {_usd(c['per_1k'])} | {_pct(c['cut_vs_reference'])} |")

    lines += ["", "## Empty and cut-off answers", "",
              "| System | Max tokens | Effort | Answers | Empty | Hit token limit | Empty by slice |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for sid, s in ranked:
        a = s["answers"]
        by_slice = ", ".join(f"{sl} {n}" for sl, n in sorted(a["empty_by_slice"].items())) or "-"
        hit = "-" if a["hit_token_limit"] is None else a["hit_token_limit"]
        cap = "-" if a["max_tokens"] is None else a["max_tokens"]
        lines.append(f"| {sid} | {cap} | {s['effort'] or '-'} | {a['answered']} | {a['empty']} | "
                     f"{hit} | {by_slice} |")
    lines += ["", EMPTY_NOTE]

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
    if rec is None:
        rec = recommend(crit, stats, prices, manifest.get("split"))
    lines += ["", f"Recommendation: {rec['text']}"]
    return "\n".join(lines) + "\n"


def summarize(folder: Path, prices: dict | None = None, source: str | None = None) -> tuple[str, dict]:
    """Summarise an experiment. Cost, the criteria and the recommendation always use the
    committed config.PRICES. `prices`, if given, only adds a sensitivity section; `source`
    names where it came from (main passes the --prices file path), "argument" by default."""
    committed = config.PRICES
    src = {"source": "config", "as_of": config.PRICES_AS_OF, "url": config.PRICES_URL}
    manifest, runs = load_experiment(folder)
    stats = {sid: system_stats(rs) for sid, rs in runs.items()}
    pair = paired(runs.get(criteria.REFERENCE, []), runs.get(criteria.CANDIDATE, []))
    crit = check_criteria(stats, pair, committed)
    ref = stats.get(criteria.REFERENCE)
    costs = {sid: cost_block(sid, s, ref, committed) for sid, s in stats.items()}
    for sid, s in stats.items():
        s["cost"] = costs[sid]
    rec = recommend(crit, stats, committed, manifest.get("split"))
    summary = {"name": manifest["name"], "systems": stats, "paired": pair, "criteria": crit,
               "prices": {**src, "table": committed}, "recommendation": rec,
               "empty_answers": {
                   "total": sum(s["answers"]["empty"] for s in stats.values()),
                   "systems": {sid: s["answers"]["empty"] for sid, s in stats.items()
                               if s["answers"]["empty"]},
                   "warning": empty_warning(stats, _ranked_ids(stats))}}
    sensitivity = None
    if prices is not None:
        other = {sid: cost_block(sid, s, ref, prices) for sid, s in stats.items()}
        sensitivity = {"source": source or "argument", "table": prices, "affects_decision": False,
                       "systems": {sid: {"per_1k": c["per_1k"], "cut_vs_reference": c["cut_vs_reference"]}
                                   for sid, c in other.items()}}
        summary["sensitivity"] = sensitivity
    return render(manifest, stats, pair, crit, committed, src, costs, rec, sensitivity), summary


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", help="Experiment folder containing manifest.json")
    p.add_argument("--prices", help="Optional JSON of USD per 1M tokens per model, shown as a sensitivity "
                                         "section; the decision always uses config.PRICES")
    p.add_argument("--out", help="Also write the markdown here")
    args = p.parse_args(argv)

    folder = Path(args.folder)
    prices = json.loads(Path(args.prices).read_text()) if args.prices else None
    markdown, summary = summarize(folder, prices, source=args.prices)
    (folder / "summary.json").write_text(json.dumps(summary, indent=2))
    if summary["empty_answers"]["warning"]:
        print(summary["empty_answers"]["warning"], file=sys.stderr)
    if args.out:
        Path(args.out).write_text(markdown)
    print(markdown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
