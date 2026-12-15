#!/usr/bin/env python3
"""Eval regression gate for CI: run the dev set, check the judge, compare with a baseline.

    python ci_gate.py                                   # dev set vs baselines/dev.json
    python ci_gate.py --split test --baseline prev.json # weekly drift check
    python ci_gate.py --update-baseline                 # accept the current run as the baseline

Fails (exit 1) when:
  * the pass rate drops more than --noise-band below the baseline,
  * a must-pass item (dataset "must_pass": true) that passed in the baseline now fails,
  * a judge canary fails: the "I don't know" floor or the shuffled-answer baseline scores
    above its ceiling, or the judge mislabels a canary in canaries.json. That means the
    grader is broken, not the model, and the report says so.

Empty answers (for example when reasoning uses up max_tokens) only add a warning: they are
already scored as fails, so they never change the exit code on their own.

Writes a markdown report to --summary (defaults to $GITHUB_STEP_SUMMARY when set).
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from pathlib import Path

import compare
import config
import eval_runner
import scorers
import systems
from llm_client import AnswerCache, ModelUnavailable, RateLimitExhausted
from metrics import answer_health

# Floor baselines must stay near zero. The floor may pass genuinely unanswerable items,
# so its ceiling is the share of those items plus a margin.
SHUFFLED_CEILING = 0.10
FLOOR_MARGIN = 0.10
DEFAULT_NOISE_BAND = 0.05   # replace with the spread measured across 3 runs (criteria.py)


def subset(items: list[dict], k: int, seed: int = 0) -> list[dict]:
    """Up to k items, spread over slices, deterministic."""
    by_slice: dict[str, list[dict]] = {}
    for i in items:
        by_slice.setdefault(i.get("slice") or "all", []).append(i)
    rng = random.Random(seed)
    for v in by_slice.values():
        rng.shuffle(v)
    picked: list[dict] = []
    while len(picked) < k and any(by_slice.values()):
        for name in sorted(by_slice):
            if by_slice[name] and len(picked) < k:
                picked.append(by_slice[name].pop())
    return picked


def _pass_rate(result: dict) -> float:
    rows = result["results"]
    return sum(r["score_result"]["passed"] for r in rows) / len(rows) if rows else 0.0


def judge_canaries(cfg: eval_runner.RunConfig, reference: dict, items: list[dict],
                   canaries: list[dict], out_dir: Path, n_baseline: int) -> dict:
    """Run the floor and shuffled baselines on a subset, and the labelled canaries."""
    probe = subset(items, n_baseline)
    probe_ids = [i["id"] for i in probe]
    base = {k: v for k, v in vars(cfg).items() if k not in ("ids", "out", "run_name")}

    floor_cfg = eval_runner.RunConfig(**{**base, "ids": probe_ids, "run_name": "floor-idk",
                                         "out": str(out_dir / "canary_floor.json"),
                                         "model": "baseline:floor"})
    floor = eval_runner.run_eval(floor_cfg, quiet=True, answers=systems.floor_answers(probe_ids))

    # Unanswerable items are left out: their right answers ("this can't be known") are
    # interchangeable, so a swapped answer can be correct.
    answerable = {i["id"] for i in probe if i.get("answerable") is not False}
    ref_answers = {r["id"]: r["actual"] for r in reference["results"]
                   if r["id"] in answerable and r.get("actual") is not None}
    shuffled = None
    if len(ref_answers) >= 2:
        sh_cfg = eval_runner.RunConfig(**{**base, "ids": list(ref_answers), "run_name": "shuffled",
                                          "out": str(out_dir / "canary_shuffled.json"),
                                          "model": "baseline:shuffled"})
        shuffled = eval_runner.run_eval(sh_cfg, quiet=True, answers=systems.shuffled_answers(ref_answers))

    unanswerable_share = sum(1 for i in probe if i.get("answerable") is False) / max(len(probe), 1)
    floor_ceiling = unanswerable_share + FLOOR_MARGIN

    mislabelled = []
    options = eval_runner._scorer_options(cfg, AnswerCache() if cfg.use_cache else None)
    for c in canaries:
        r = scorers.score(cfg.scorer, c, c["answer"], **options)
        if r["passed"] != (c["label"] == "pass"):
            mislabelled.append({"id": c["id"], "expected": c["label"],
                                "judge": "pass" if r["passed"] else "fail", "reason": r["reason"]})

    floor_rate = _pass_rate(floor) if floor else 0.0
    shuffled_rate = _pass_rate(shuffled) if shuffled else None
    problems = []
    if floor_rate > floor_ceiling:
        problems.append(f"floor baseline passed {floor_rate:.0%} (ceiling {floor_ceiling:.0%})")
    if shuffled_rate is not None and shuffled_rate > SHUFFLED_CEILING:
        problems.append(f"shuffled baseline passed {shuffled_rate:.0%} (ceiling {SHUFFLED_CEILING:.0%})")
    for m in mislabelled:
        problems.append(f"canary {m['id']}: judge said {m['judge']}, label is {m['expected']}")
    return {"floor_rate": floor_rate, "floor_ceiling": floor_ceiling, "shuffled_rate": shuffled_rate,
            "canaries": len(canaries), "mislabelled": mislabelled, "problems": problems}


def empty_warning(report: dict) -> str | None:
    """Warning text when the gate's own run has empty answers, or None."""
    a = report.get("answers") or {}
    if not a.get("empty"):
        return None
    hit = "" if a.get("hit_token_limit") is None else f" ({a['hit_token_limit']} hit the token limit)"
    return (f"Warning: {a['empty']} of {a['answered']} answers came back empty{hit}. Empty answers are "
            "scored as fails, so a drop in pass rate may come from the token limit rather than "
            "answer quality.")


def render(report: dict) -> str:
    lines = ["# Eval regression gate", ""]
    verdict = "PASSED" if report["ok"] else "FAILED"
    lines.append(f"**{verdict}** · {report['run_name']} on the {report['split']} split "
                 f"({report['n_items']} items) · judge {report['judge']}")
    warning = empty_warning(report)
    if warning:
        lines += ["", warning]
    lines.append("")
    if report["failures"]:
        lines.append("Failures:")
        lines += [f"- {f}" for f in report["failures"]]
        lines.append("")
    c = report["canary"]
    if c:
        state = "grader looks healthy" if not c["problems"] else "GRADER PROBLEM: fix the judge, not the model"
        shuffled = "n/a" if c["shuffled_rate"] is None else f"{c['shuffled_rate']:.0%}"
        lines += ["## Judge canaries", "",
                  f"{state}. Floor baseline {c['floor_rate']:.0%} (ceiling {c['floor_ceiling']:.0%}), "
                  f"shuffled baseline {shuffled} (ceiling {SHUFFLED_CEILING:.0%}), "
                  f"{c['canaries'] - len(c['mislabelled'])}/{c['canaries']} labelled canaries correct.", ""]
    if report.get("comparison_md"):
        lines.append(report["comparison_md"])
    elif report.get("pass_rate") is not None:
        lines.append(f"Pass rate {report['pass_rate']:.1%}. No baseline to compare with yet.")
    return "\n".join(lines) + "\n"


def run_gate(args: argparse.Namespace) -> tuple[int, dict]:
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = eval_runner.RunConfig(
        model=args.model, prompt_name=args.prompt, temperature=0.0, scorer="llm_judge",
        judge_model=args.judge_model, judge_mode=args.judge_mode, dataset=args.dataset,
        split=args.split, run_name=f"ci-{args.split}", out=str(out_dir / f"{args.split}.json"),
        use_cache=not args.no_cache,
    )
    current = eval_runner.run_eval(cfg, quiet=True)
    if current is None:
        raise SystemExit(f"No items in the {args.split} split of {args.dataset}")
    items = eval_runner.load_dataset(args.dataset, split=args.split)

    failures: list[str] = []
    canary = None
    if not args.skip_canaries:
        canaries = json.loads(Path(args.canaries).read_text()) if Path(args.canaries).exists() else []
        canary = judge_canaries(cfg, current, items, canaries, out_dir, args.baseline_items)
        failures += [f"judge canary: {p}" for p in canary["problems"]]

    comparison_md = None
    baseline_path = Path(args.baseline)
    if baseline_path.exists():
        base = json.loads(baseline_path.read_text())
        result = compare.compare(base, current)
        must_pass = [i["id"] for i in items if i.get("must_pass")]
        bad = compare.must_pass_violations(base, current, must_pass)
        reasons = compare.gate(result, args.noise_band, bad)
        failures += reasons
        comparison_md = compare.render_markdown(result, args.noise_band, reasons)

    if args.update_baseline:
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(json.dumps(current, indent=2, ensure_ascii=False))
        print(f"Baseline written to {baseline_path}")

    report = {
        "ok": not failures,
        "run_name": cfg.run_name,
        "split": args.split,
        "n_items": current["total"],
        "judge": f"{cfg.judge_model} ({cfg.judge_mode})",
        "pass_rate": _pass_rate(current),
        "failures": failures,
        "canary": canary,
        "comparison_md": comparison_md,
        "answers": answer_health(current["results"]),
    }
    return (0 if report["ok"] or args.update_baseline else 1), report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--split", default="dev", choices=["dev", "test"])
    p.add_argument("--dataset", default=config.DATASET_PATH)
    p.add_argument("--canaries", default="canaries.json")
    p.add_argument("--baseline", default=None, help="Default: baselines/<split>.json")
    p.add_argument("--model", default=config.TARGET_MODEL)
    p.add_argument("--prompt", default=config.PROMPT_NAME)
    p.add_argument("--judge-model", default=config.JUDGE_MODEL)
    p.add_argument("--judge-mode", default=config.JUDGE_MODE, choices=list(scorers.JUDGE_MODES))
    p.add_argument("--noise-band", type=float, default=DEFAULT_NOISE_BAND)
    p.add_argument("--baseline-items", type=int, default=10,
                   help="Items used for the floor and shuffled canaries")
    p.add_argument("--skip-canaries", action="store_true")
    p.add_argument("--update-baseline", action="store_true")
    p.add_argument("--no-cache", action="store_true")
    p.add_argument("--out-dir", default="runs/ci")
    p.add_argument("--summary", default=os.environ.get("GITHUB_STEP_SUMMARY"),
                   help="Append the markdown report here")
    return p


def _emit(markdown: str, summary: str | None) -> None:
    """Print the markdown and append it to the GitHub step summary, if one is set."""
    print(markdown)
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(markdown)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    args.baseline = args.baseline or f"baselines/{args.split}.json"
    if not os.environ.get("GROQ_API_KEY"):
        print("GROQ_API_KEY is not set; the eval gate needs it.")
        return 1
    try:
        code, report = run_gate(args)
    except ModelUnavailable as exc:
        markdown = (f"# Eval regression gate\n\n**FAILED**: {exc}\n\n"
                    "The provider no longer serves this model. Update `config.py` (and `systems.py` / "
                    "`agreement.py` if they name it); `python check_models.py` lists every configured model "
                    "and whether Groq still serves it.\n")
        print(f"::error::{exc}")
        _emit(markdown, args.summary)
        return 1
    except RateLimitExhausted as exc:
        # Not a regression: no gate.json, and the baseline is left alone.
        markdown = (f"# Eval regression gate\n\n**FAILED**: Groq rate limit reached ({exc}).\n\n"
                    "The gate could not finish its calls: re-run the job after the limit resets; "
                    "this is not a regression. Answers and verdicts obtained so far are cached.\n")
        print(f"::error::{exc}")
        _emit(markdown, args.summary)
        return 1
    warning = empty_warning(report)
    if warning:
        print(f"::warning::{warning}")
    markdown = render(report)
    _emit(markdown, args.summary)
    (Path(args.out_dir) / "gate.json").write_text(json.dumps(report, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
