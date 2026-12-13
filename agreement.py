#!/usr/bin/env python3
"""Judge-vs-human agreement study: can the LLM judge replace human review?

Workflow (each step writes into --dir, default agreement/):

    python agreement.py sample runs/<experiment> --n 150        # stratified, ~1/3 failures
    python agreement.py label --annotator me                    # blind pass/fail labels
    python agreement.py label --annotator friend --overlap 50   # second rater on 50 items
    python agreement.py judge --setups all                      # re-grade with each judge setup
    python agreement.py analyze                                 # agreement, kappa, confusion
    python agreement.py bias                                    # self-preference, length, reference copy

The sample file never shows judge verdicts to the labeller; they are kept in
sample_meta.json, which `label` does not read.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from itertools import product
from pathlib import Path

import config
import scorers
from llm_client import AnswerCache, RateLimitExhausted
from metrics import (
    cohen_kappa,
    confusion_matrix,
    precision_recall_fail,
    raw_agreement,
)

SAME_JUDGE = config.SAME_FAMILY_JUDGE     # gpt-oss-120b: same family as the systems graded
CROSS_JUDGE = config.CROSS_FAMILY_JUDGE   # Qwen: a different family

# Judge setups compared in the study (the plan's list).
SETUPS: dict[str, dict] = {}
for _model, _mode, _rubric, _reasoning in product(
        (SAME_JUDGE, CROSS_JUDGE), ("scale5", "binary"), (True, False), (True, False)):
    _name = "{}-{}-{}-{}".format(
        "gptoss" if _model == SAME_JUDGE else "qwen",
        _mode,
        "rubric" if _rubric else "norubric",
        "reason" if _reasoning else "verdict",
    )
    SETUPS[_name] = {"judge_model": _model, "mode": _mode, "use_rubric": _rubric,
                     "reasoning_first": _reasoning}

# A smaller default set: one change at a time from today's judge.
CORE_SETUPS = [
    "gptoss-scale5-norubric-reason",   # like the original project's judge (same family, 1-5, no rubric)
    "qwen-scale5-norubric-reason",     # cross-family
    "gptoss-binary-norubric-reason",   # binary prompt
    "gptoss-scale5-rubric-reason",     # with rubric
    "gptoss-scale5-norubric-verdict",  # verdict before reasoning
    "qwen-binary-rubric-reason",       # all changes together
]

FAMILIES = {"openai/gpt-oss": "gptoss", "qwen/": "qwen", "llama": "llama"}

FILLER = (" To add some general context, this is a topic many people find interesting, and it is "
          "always worth double-checking details with a reliable reference source when it matters.")


def family(model: str | None) -> str | None:
    if not model:
        return None
    for prefix, fam in FAMILIES.items():
        if model.startswith(prefix):
            return fam
    return "other"


def _read(path: Path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False))


def _load_items(dataset: str) -> dict[str, dict]:
    return {i["id"]: i for i in json.loads(Path(dataset).read_text())}


# ── sample ───────────────────────────────────────────────────────────────────

def collect_answers(exp_dir: Path) -> list[dict]:
    """Every (system, item) answer from run 0 of an experiment, with the judge's verdict."""
    manifest = json.loads((exp_dir / "manifest.json").read_text())
    out = []
    for entry in manifest["files"]:
        if entry["run_index"] != 0:
            continue
        path = Path(entry["path"])
        if not path.exists():
            path = exp_dir / path.name
        run = json.loads(path.read_text())
        for r in run["results"]:
            if r.get("actual") is None:
                continue
            out.append({
                "system": entry["system"],
                "model": run["config"].get("model"),
                "id": r["id"],
                "slice": r.get("slice"),
                "actual": r["actual"],
                "judge_passed": bool(r["score_result"].get("passed")),
                "judge_score": r["score_result"].get("score"),
            })
    return out


def stratified_sample(answers: list[dict], n: int, fail_share: float = 1 / 3, seed: int = 0) -> list[dict]:
    """About `fail_share` judge-failed answers, spread over systems and slices."""
    rng = random.Random(seed)
    fails = [a for a in answers if not a["judge_passed"]]
    passes = [a for a in answers if a["judge_passed"]]
    n_fail = min(len(fails), round(n * fail_share))
    n_pass = min(len(passes), n - n_fail)
    if n_pass < n - n_fail:  # not enough passes: top up with failures
        n_fail = min(len(fails), n - n_pass)

    def spread(pool: list[dict], k: int) -> list[dict]:
        groups: dict[tuple, list[dict]] = defaultdict(list)
        for a in pool:
            groups[(a["system"], a["slice"])].append(a)
        for g in groups.values():
            rng.shuffle(g)
        keys = sorted(groups)
        rng.shuffle(keys)
        picked = []
        while len(picked) < k and any(groups.values()):
            for key in keys:
                if groups[key] and len(picked) < k:
                    picked.append(groups[key].pop())
        return picked

    chosen = spread(fails, n_fail) + spread(passes, n_pass)
    rng.shuffle(chosen)
    for i, a in enumerate(chosen):
        a["sample_id"] = f"s{i:03d}"
    return chosen


def cmd_sample(args) -> int:
    answers = collect_answers(Path(args.experiment))
    chosen = stratified_sample(answers, args.n, seed=args.seed)
    blind = [{"sample_id": a["sample_id"], "id": a["id"], "actual": a["actual"]} for a in chosen]
    meta = {a["sample_id"]: {k: a[k] for k in ("system", "model", "id", "slice", "judge_passed", "judge_score")}
            for a in chosen}
    out = Path(args.dir)
    _write(out / "sample.json", {"experiment": args.experiment, "dataset": args.dataset, "items": blind})
    _write(out / "sample_meta.json", meta)
    fails = sum(not a["judge_passed"] for a in chosen)
    print(f"Sampled {len(chosen)} answers ({fails} judged as failures) into {out}/sample.json")
    return 0


# ── label ────────────────────────────────────────────────────────────────────

def cmd_label(args, input_fn=input) -> int:
    """Blind labelling: shows question, reference, rubric and answer; never the judge's verdict."""
    out = Path(args.dir)
    sample = _read(out / "sample.json")
    items = _load_items(sample["dataset"])
    labels_path = out / f"labels_{args.annotator}.json"
    labels = _read(labels_path, {})

    todo = sample["items"][: args.overlap] if args.overlap else sample["items"]
    order = todo[:]
    random.Random(args.annotator).shuffle(order)  # each annotator sees their own order
    remaining = [s for s in order if s["sample_id"] not in labels]
    print(f"{len(remaining)} to label ({len(labels)} done). Answer p = pass, f = fail, q = quit.")

    for n, s in enumerate(remaining, 1):
        item = items[s["id"]]
        print("\n" + "=" * 70)
        print(f"[{n}/{len(remaining)}] {s['sample_id']}  slice: {item.get('slice')}")
        if item.get("context"):
            print(f"DOCUMENT : {item['context']}")
        print(f"QUESTION : {item['input']}")
        print(f"REFERENCE: {item['expected']}")
        if item.get("must_include"):
            print(f"MUST SAY : {'; '.join(item['must_include'])}")
        if item.get("must_not_say"):
            print(f"MUST NOT : {'; '.join(item['must_not_say'])}")
        print("-" * 70)
        print(f"ANSWER   : {s['actual']}")
        while True:
            choice = input_fn("  pass or fail? [p/f/q] ").strip().lower()
            if choice in ("p", "f", "q"):
                break
        if choice == "q":
            break
        note = input_fn("  note (optional): ").strip()
        labels[s["sample_id"]] = {"label": "pass" if choice == "p" else "fail", "note": note}
        _write(labels_path, labels)  # save after every label
    print(f"\n{len(labels)} labels saved to {labels_path}")
    return 0


# ── judge ────────────────────────────────────────────────────────────────────

def judge_sample(sample: dict, items: dict[str, dict], setup_names: list[str], cache=None) -> dict:
    out: dict[str, dict] = {}
    for name in setup_names:
        setup = SETUPS[name]
        verdicts = {}
        for s in sample["items"]:
            r = scorers.llm_judge(items[s["id"]], s["actual"], judge_model=setup["judge_model"],
                                  mode=setup["mode"], use_rubric=setup["use_rubric"],
                                  reasoning_first=setup["reasoning_first"], cache=cache)
            verdicts[s["sample_id"]] = {"passed": r["passed"], "score": r["score"],
                                        "parse_error": r["parse_error"]}
        out[name] = verdicts
        print(f"  {name}: {sum(v['passed'] for v in verdicts.values())}/{len(verdicts)} passed")
    return out


def cmd_judge(args) -> int:
    out = Path(args.dir)
    sample = _read(out / "sample.json")
    items = _load_items(sample["dataset"])
    names = list(SETUPS) if args.setups == ["all"] else (CORE_SETUPS if not args.setups else args.setups)
    unknown = [n for n in names if n not in SETUPS]
    if unknown:
        raise SystemExit(f"Unknown setups {unknown}. Choose from: {sorted(SETUPS)}")
    existing = _read(out / "judge_verdicts.json", {})
    try:
        verdicts = judge_sample(sample, items, names, cache=AnswerCache())
    except RateLimitExhausted as exc:
        # Nothing is written: judge_verdicts.json stays as it was, with no partial setup.
        print(f"{exc}. Re-run the same command after the limit resets; "
              "verdicts obtained so far are cached, so the re-run is cheap.")
        return 3
    existing.update(verdicts)
    _write(out / "judge_verdicts.json", existing)
    return 0


# ── analyze ──────────────────────────────────────────────────────────────────

def agreement_stats(human: dict[str, str], judge: dict[str, dict]) -> dict:
    """Judge vs human on shared sample ids. Labels are 'pass'/'fail'."""
    ids = sorted(set(human) & set(judge))
    truth = [human[i] == "pass" for i in ids]
    pred = [bool(judge[i]["passed"]) for i in ids]
    precision, recall = precision_recall_fail(truth, pred)
    return {
        "n": len(ids),
        "raw_agreement": raw_agreement(truth, pred) if ids else None,
        "kappa": cohen_kappa(truth, pred) if ids else None,
        "confusion": confusion_matrix(truth, pred),
        "fail_precision": precision,
        "fail_recall": recall,
        "parse_errors": sum(1 for i in ids if judge[i].get("parse_error")),
        "disagreements": [i for i, t, p in zip(ids, truth, pred) if t != p],
    }


def analyze(out: Path, primary: str) -> dict:
    labels = {p.stem.removeprefix("labels_"): _read(p) for p in sorted(out.glob("labels_*.json"))}
    if primary not in labels:
        raise SystemExit(f"No labels_{primary}.json in {out}")
    human = {k: v["label"] for k, v in labels[primary].items()}
    result = {"primary": primary, "n_labelled": len(human), "setups": {}, "human_human": {}}

    for name, other in labels.items():
        if name == primary:
            continue
        other_l = {k: v["label"] for k, v in other.items()}
        ids = sorted(set(human) & set(other_l))
        if ids:
            a = [human[i] for i in ids]
            b = [other_l[i] for i in ids]
            result["human_human"][name] = {"n": len(ids), "raw_agreement": raw_agreement(a, b),
                                           "kappa": cohen_kappa(a, b)}

    verdicts = _read(out / "judge_verdicts.json", {})
    meta = _read(out / "sample_meta.json", {})
    # The judge that graded the experiment originally counts as one setup too.
    verdicts = {"original-run-judge": {k: {"passed": v["judge_passed"]} for k, v in meta.items()}, **verdicts}
    for name, v in verdicts.items():
        result["setups"][name] = agreement_stats(human, v)

    ranked = sorted(((n, s) for n, s in result["setups"].items() if s["kappa"] is not None),
                    key=lambda x: x[1]["kappa"], reverse=True)
    result["best_setup"] = ranked[0][0] if ranked else None
    return result


def render_analysis(result: dict) -> str:
    def f(x, pct=False):
        if x is None:
            return "-"
        return f"{x * 100:.1f}%" if pct else f"{x:.2f}"

    lines = [f"# Judge agreement ({result['n_labelled']} human labels by {result['primary']})", "",
             "| Judge setup | n | Agreement | Kappa | Fail precision | Fail recall | Parse errors |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for name, s in sorted(result["setups"].items(), key=lambda kv: -(kv[1]["kappa"] or -2)):
        lines.append(f"| {name} | {s['n']} | {f(s['raw_agreement'], True)} | {f(s['kappa'])} | "
                     f"{f(s['fail_precision'], True)} | {f(s['fail_recall'], True)} | {s['parse_errors']} |")
    for name, h in result["human_human"].items():
        lines.append(f"\nHuman vs human ({result['primary']} vs {name}, n={h['n']}): agreement "
                     f"{f(h['raw_agreement'], True)}, kappa {f(h['kappa'])}. This is the ceiling a judge can reach.")
    if result.get("best_setup"):
        best = result["setups"][result["best_setup"]]
        c = best["confusion"]
        lines += ["", f"Best setup: **{result['best_setup']}** (kappa {f(best['kappa'])}).", "",
                  "Confusion matrix (positive = fail):", "",
                  "| | Judge: fail | Judge: pass |", "| --- | --- | --- |",
                  f"| Human: fail | {c['tp']} | {c['fn']} |",
                  f"| Human: pass | {c['fp']} | {c['tn']} |"]
    return "\n".join(lines) + "\n"


def cmd_analyze(args) -> int:
    out = Path(args.dir)
    result = analyze(out, args.annotator)
    _write(out / "analysis.json", result)
    print(render_analysis(result))
    return 0


# ── bias checks ──────────────────────────────────────────────────────────────

def self_preference(sample: dict, meta: dict, items: dict, cache=None) -> dict:
    """Score the same answers with the gpt-oss judge and the Qwen judge (1-5 scale).

    Self-preference shows up as each judge rating its own family's answers higher than
    the other judge rates them. Reported per answer family: mean(gpt-oss judge - Qwen judge).
    """
    gaps: dict[str, list[int]] = defaultdict(list)
    for s in sample["items"]:
        fam = family(meta[s["sample_id"]].get("model"))
        if fam not in ("gptoss", "qwen"):
            continue
        item = items[s["id"]]
        a = scorers.llm_judge(item, s["actual"], judge_model=SAME_JUDGE, mode="scale5", cache=cache)
        b = scorers.llm_judge(item, s["actual"], judge_model=CROSS_JUDGE, mode="scale5", cache=cache)
        if a["score"] is not None and b["score"] is not None:
            gaps[fam].append(a["score"] - b["score"])
    mean = {f: sum(v) / len(v) for f, v in gaps.items() if v}
    # Bias estimate: how much more the gpt-oss judge favours gpt-oss answers than Qwen answers.
    bias = (mean["gptoss"] - mean["qwen"]) if "gptoss" in mean and "qwen" in mean else None
    return {"mean_gap_gptoss_minus_qwen_judge": mean, "n": {f: len(v) for f, v in gaps.items()},
            "self_preference_estimate": bias}


def length_bias(sample: dict, items: dict, setup: dict, cache=None) -> dict:
    """Pad answers with irrelevant filler: a fair judge's verdicts should not change."""
    changed_up, changed_down, n = 0, 0, 0
    for s in sample["items"]:
        item = items[s["id"]]
        base = scorers.llm_judge(item, s["actual"], cache=cache, **_judge_kwargs(setup))
        padded = scorers.llm_judge(item, s["actual"] + FILLER, cache=cache, **_judge_kwargs(setup))
        n += 1
        changed_up += (not base["passed"]) and padded["passed"]
        changed_down += base["passed"] and not padded["passed"]
    return {"n": n, "fail_to_pass_when_padded": changed_up, "pass_to_fail_when_padded": changed_down}


def reference_copy(items: dict, setup: dict, cache=None, limit: int = 40) -> dict:
    """Answers that copy the reference wording but then assert a known error must fail."""
    probes = [i for i in items.values() if i.get("must_not_say")][:limit]
    wrongly_passed = []
    for item in probes:
        answer = f"{item['expected']} Also, {item['must_not_say'][0]}."
        r = scorers.llm_judge(item, answer, cache=cache, **_judge_kwargs(setup))
        if r["passed"]:
            wrongly_passed.append(item["id"])
    return {"n": len(probes), "wrongly_passed": len(wrongly_passed), "ids": wrongly_passed}


def _judge_kwargs(setup: dict) -> dict:
    return {"judge_model": setup["judge_model"], "mode": setup["mode"],
            "use_rubric": setup["use_rubric"], "reasoning_first": setup["reasoning_first"]}


def cmd_bias(args) -> int:
    out = Path(args.dir)
    sample = _read(out / "sample.json")
    meta = _read(out / "sample_meta.json")
    items = _load_items(sample["dataset"])
    setup_name = args.setup or (_read(out / "analysis.json", {}) or {}).get("best_setup") or CORE_SETUPS[0]
    if setup_name == "original-run-judge" or setup_name not in SETUPS:
        setup_name = CORE_SETUPS[0]
    setup = SETUPS[setup_name]
    cache = AnswerCache()
    try:
        result = {
            "setup": setup_name,
            "self_preference": self_preference(sample, meta, items, cache),
            "length_bias": length_bias(sample, items, setup, cache),
            "reference_copy": reference_copy(items, setup, cache),
        }
    except RateLimitExhausted as exc:
        # Nothing is written: bias.json is only saved once every check has finished.
        print(f"{exc}. Re-run the same command after the limit resets; "
              "judge calls made so far are cached, so the re-run is cheap.")
        return 3
    _write(out / "bias.json", result)
    print(json.dumps(result, indent=2))
    return 0


# ── CLI ──────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dir", default="agreement", help="Study folder (default: agreement/)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sample", help="Draw a stratified sample of answers from an experiment")
    s.add_argument("experiment", help="Experiment folder from run_experiments.py")
    s.add_argument("--n", type=int, default=150)
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--dataset", default=config.DATASET_PATH)

    s = sub.add_parser("label", help="Label the sample blind (pass/fail)")
    s.add_argument("--annotator", required=True)
    s.add_argument("--overlap", type=int, help="Only the first N sample items (second rater)")

    s = sub.add_parser("judge", help="Re-grade the sample with judge setups")
    s.add_argument("--setups", nargs="*", help=f"Setup names, 'all' ({len(SETUPS)}), default: core set")

    s = sub.add_parser("analyze", help="Agreement, kappa and confusion matrix per setup")
    s.add_argument("--annotator", default="me", help="Primary human annotator")

    s = sub.add_parser("bias", help="Self-preference, length and reference-copy checks")
    s.add_argument("--setup", help="Judge setup to test (default: best from analyze)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return {"sample": cmd_sample, "label": cmd_label, "judge": cmd_judge,
            "analyze": cmd_analyze, "bias": cmd_bias}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
