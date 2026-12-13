#!/usr/bin/env python3
"""Run several systems (and ablations) on the same items with the same judge, N times each.

    python run_experiments.py --dry-run                         # plan + API call estimate
    python run_experiments.py --split test --runs 3             # all 8 systems
    python run_experiments.py --systems gptoss20b-minimal gptoss120b-default --runs 1 --split dev
    python run_experiments.py --ablations all --runs 3

One result file per system and run lands in runs/<experiment>/<system>__run<N>.json, plus
manifest.json. Complete files are skipped on re-run (resume after hitting a daily limit);
files with model or scorer errors are redone unless --keep-errors is given; pass --force to
redo every file. If Groq's rate limit runs out, the run stops, writes a manifest with
"complete": false and exits with code 3: re-run the same command after the limit resets.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import fields
from datetime import datetime
from pathlib import Path

import config
import eval_runner
import systems as sysreg
from llm_client import ModelUnavailable, RateLimitExhausted

_RUNCONFIG_FIELDS = {f.name for f in fields(eval_runner.RunConfig)}

EXIT_RATE_LIMITED = 3
ERROR_KINDS = {"model_error", "scorer_error"}


def is_complete(result: dict) -> bool:
    """False if any row failed. Rows written before error_kind existed count as failed when
    they have no answer."""
    for row in result.get("results", []):
        if "error_kind" in row:
            if row["error_kind"] in ERROR_KINDS:
                return False
        elif row.get("actual") is None:
            return False
    return True


def select(system_ids: list[str] | None, ablation_ids: list[str] | None) -> list[sysreg.System]:
    if system_ids == ["none"]:
        chosen = []
    elif not system_ids or system_ids == ["all"]:
        chosen = list(sysreg.SYSTEMS)
    else:
        chosen = [sysreg.get_system(s) for s in system_ids]
    if ablation_ids:
        chosen = chosen + (sysreg.ABLATIONS if ablation_ids == ["all"] else [
            sysreg.get_system(a) for a in ablation_ids])
    # A shuffled baseline needs its source system in the same experiment.
    for s in list(chosen):
        if s.kind == "shuffled" and s.source not in {c.id for c in chosen}:
            chosen.append(sysreg.get_system(s.source))
    return sysreg.run_order(chosen)


def estimate_calls(chosen: list[sysreg.System], n_items: int, runs: int, scorer: str) -> dict:
    answering = sum(1 for s in chosen if s.kind == "model" and s.id != "abl-judge-swap")
    judged = len(chosen) if scorer == "llm_judge" else 0
    return {
        "answer_calls": answering * n_items * runs,
        "judge_calls": judged * n_items * runs,
        "total_calls": (answering + judged) * n_items * runs,
    }


def config_for(system: sysreg.System, base: dict, out: Path, run_index: int) -> eval_runner.RunConfig:
    values = dict(base)
    values.update(
        run_name=system.id,
        run_index=run_index,
        out=str(out),
        prompt_name=system.prompt,
        few_shot=system.few_shot,
    )
    if system.model:
        values["model"] = system.model
    else:
        values["model"] = f"baseline:{system.kind}"
    for key, value in system.overrides.items():
        if key not in _RUNCONFIG_FIELDS:
            raise ValueError(f"{system.id}: unknown override '{key}'")
        values[key] = value
    if system.id == "abl-judge-swap":
        # Re-score the reference answers: same cache entries as the reference system.
        values["model"] = sysreg.get_system(sysreg.REFERENCE).model
    return eval_runner.RunConfig(**values)


def run_experiment(args: argparse.Namespace, *, quiet: bool = True) -> dict:
    chosen = select(args.systems, args.ablations)
    items = eval_runner.load_dataset(args.dataset, split=args.split, slices=args.slices)
    if not items:
        raise SystemExit("No items matched --split / --slices.")
    item_ids = [i["id"] for i in items]
    declined = {i["id"] for i in items if i.get("answerable") is False}
    estimate = estimate_calls(chosen, len(items), args.runs, args.scorer)

    out_dir = Path(args.out_dir) / args.name
    print(f"Experiment '{args.name}': {len(chosen)} systems x {len(items)} items x {args.runs} run(s)")
    print(f"  Systems : {', '.join(s.id for s in chosen)}")
    print(f"  Estimated API calls (before cache): {estimate}")
    if args.dry_run:
        return {"estimate": estimate, "systems": [s.id for s in chosen], "files": []}

    base = dict(
        scorer=args.scorer,
        judge_model=args.judge_model,
        judge_mode=args.judge_mode,
        judge_rubric=args.judge_rubric,
        dataset=args.dataset,
        split=args.split,
        slices=args.slices,
        temperature=args.temperature,
        use_cache=not args.no_cache,
    )

    files = []
    try:
        for run_index in range(args.runs):
            answers_by_system: dict[str, dict[str, str]] = {}
            for system in chosen:
                out = out_dir / f"{system.id}__run{run_index}.json"
                cfg = config_for(system, base, out, run_index)

                result = None
                if out.exists() and not args.force:
                    result = json.loads(out.read_text())
                    if is_complete(result):
                        print(f"  [run {run_index}] {system.id}: exists, skipped")
                    elif getattr(args, "keep_errors", False):
                        print(f"  [run {run_index}] {system.id}: exists with errors, kept (--keep-errors)")
                    else:
                        print(f"  [run {run_index}] {system.id}: exists with errors, redoing")
                        result = None
                if result is None:
                    fixed = None
                    if system.kind == "floor":
                        fixed = sysreg.floor_answers(item_ids)
                    elif system.kind == "shuffled":
                        fixed = sysreg.shuffled_answers(answers_by_system[system.source], seed=run_index,
                                                        declined_ids=declined)
                    result = eval_runner.run_eval(cfg, quiet=quiet, answers=fixed)
                    passed = sum(r["score_result"]["passed"] for r in result["results"])
                    print(f"  [run {run_index}] {system.id}: {passed}/{result['total']} passed")

                answers_by_system[system.id] = {
                    r["id"]: r["actual"] for r in result["results"] if r.get("actual") is not None}
                files.append({"system": system.id, "run_index": run_index, "path": str(out)})
    except RateLimitExhausted as exc:
        stopped_at = {"system": system.id, "run_index": run_index, "error": str(exc)}
        write_manifest(args, chosen, estimate, files, out_dir, stopped_at=stopped_at)
        raise

    return write_manifest(args, chosen, estimate, files, out_dir)


def write_manifest(args: argparse.Namespace, chosen: list[sysreg.System], estimate: dict,
                   files: list[dict], out_dir: Path, *, stopped_at: dict | None = None) -> dict:
    """Write manifest.json; `stopped_at` marks an experiment cut short by a rate limit."""
    manifest = {
        "name": args.name,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "git_commit": eval_runner.git_commit(),
        "split": args.split,
        "slices": args.slices,
        "runs": args.runs,
        "scorer": args.scorer,
        "judge": {"model": args.judge_model, "mode": args.judge_mode, "rubric": args.judge_rubric},
        "reference": sysreg.REFERENCE,
        "systems": [{"id": s.id, "role": s.role, "kind": s.kind, "model": s.model,
                     "prompt": s.prompt, "few_shot": s.few_shot, "overrides": s.overrides}
                    for s in chosen],
        "estimate": estimate,
        "complete": stopped_at is None,
        "stopped_at": stopped_at,
        "files": files,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"Manifest: {out_dir / 'manifest.json'}")
    return manifest


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--name", default=datetime.now().strftime("exp-%Y%m%d-%H%M"),
                   help="Experiment name (folder under --out-dir)")
    p.add_argument("--systems", nargs="*", help="System ids, 'all' (default) or 'none'")
    p.add_argument("--ablations", nargs="*", help="Ablation ids or 'all'")
    p.add_argument("--runs", type=int, default=1, help="Repeats per system (3 for the stability check)")
    p.add_argument("--split", choices=["dev", "test"], default="test")
    p.add_argument("--slices", nargs="*")
    p.add_argument("--dataset", default=config.DATASET_PATH)
    p.add_argument("--scorer", default="llm_judge", choices=["llm_judge", "exact_match"])
    p.add_argument("--judge-model", default=config.JUDGE_MODEL)
    p.add_argument("--judge-mode", default=config.JUDGE_MODE, choices=["scale5", "binary"])
    p.add_argument("--no-rubric", dest="judge_rubric", action="store_false")
    p.add_argument("--temperature", type=float, default=config.TEMPERATURE)
    p.add_argument("--out-dir", default="runs")
    p.add_argument("--no-cache", action="store_true")
    p.add_argument("--force", action="store_true", help="Redo result files that already exist")
    p.add_argument("--keep-errors", action="store_true",
                   help="On resume, keep existing files that have model or scorer errors")
    p.add_argument("--dry-run", action="store_true", help="Print the plan and call estimate only")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    import os

    args = parse_args(argv)
    if not args.dry_run and not os.environ.get("GROQ_API_KEY"):
        print("GROQ_API_KEY environment variable not set (use --dry-run to plan without it).")
        return 1
    try:
        run_experiment(args)
    except ModelUnavailable as exc:
        print(f"Stopped: {exc}. Run `python check_models.py` to see which configured models Groq serves.")
        return 1
    except RateLimitExhausted as exc:
        print(f"Rate limit reached: {exc}. Re-run the same command after the limit resets; "
              "finished files are kept, answers are cached.")
        return EXIT_RATE_LIMITED
    return 0


if __name__ == "__main__":
    sys.exit(main())
