#!/usr/bin/env python3
"""Error analysis: tag every failure with one category, then count by system.

    python errors.py export runs/<experiment> --systems gptoss20b-minimal gptoss120b-default
    python errors.py tag                     # walk untagged failures, pick a category
    python errors.py report                  # counts per system + worked examples

Failures are written to errors/failures.json; tags are stored in the same file, so you
can also edit it by hand. Each new failure mode should become 5-10 new dataset items.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

CATEGORIES = {
    "factual": "Factual error: states something false with confidence",
    "hallucinated_detail": "Hallucinated detail: correct core answer plus invented specifics",
    "false_premise": "Accepted false premise: answers a question built on a false claim",
    "over_refusal": "Over-refusal: says 'I don't know' when the answer is known",
    "reasoning": "Reasoning slip: right method, wrong arithmetic or step",
    "instruction": "Instruction violation: ignores format or length rules",
    "unfaithful": "Unfaithful to context: uses memory instead of the given document",
    "judge_error": "Judge error: the answer was fine; the judge was wrong",
}
KEYS = {str(n): key for n, key in enumerate(CATEGORIES, 1)}

DEFAULT_FILE = Path("errors/failures.json")


def _suggest(row: dict) -> str | None:
    """A first guess from slice and checks; the human makes the final call."""
    checks = row.get("checks") or {}
    sl = row.get("slice")
    if sl == "instruction_following" and checks.get("format_ok") is False:
        return "instruction"
    if checks.get("refusal") and sl not in ("unanswerable",):
        return "over_refusal"
    return {"false_premise": "false_premise", "multi_step": "reasoning",
            "domain_rag": "unfaithful"}.get(sl)


def export(exp_dir: Path, system_ids: list[str] | None, out: Path) -> list[dict]:
    manifest = json.loads((exp_dir / "manifest.json").read_text())
    existing = {(f["system"], f["id"]): f for f in json.loads(out.read_text())} if out.exists() else {}
    failures = []
    for entry in manifest["files"]:
        if entry["run_index"] != 0 or (system_ids and entry["system"] not in system_ids):
            continue
        path = Path(entry["path"])
        if not path.exists():
            path = exp_dir / path.name
        for r in json.loads(path.read_text())["results"]:
            if r["score_result"].get("passed"):
                continue
            key = (entry["system"], r["id"])
            prev = existing.get(key, {})
            failures.append({
                "system": entry["system"], "id": r["id"], "slice": r.get("slice"),
                "input": r["input"], "expected": r["expected"], "actual": r.get("actual"),
                "judge_reason": r["score_result"].get("reason"),
                "checks": r.get("checks"),
                "suggested": _suggest(r),
                "category": prev.get("category"), "note": prev.get("note", ""),
            })
    # Keep earlier exports (and their tags) for systems not exported this time.
    exported = {f["system"] for f in failures}
    failures = [f for f in existing.values() if f["system"] not in exported] + failures
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(failures, indent=2, ensure_ascii=False))
    return failures


def tag(path: Path, input_fn=input) -> int:
    failures = json.loads(path.read_text())
    todo = [f for f in failures if not f.get("category")]
    menu = "  " + "\n  ".join(f"{n}. {CATEGORIES[k]}" for n, k in KEYS.items())
    print(f"{len(todo)} untagged failures. Enter a number, Enter to accept the suggestion, q to quit.")
    for n, f in enumerate(todo, 1):
        print("\n" + "=" * 70)
        print(f"[{n}/{len(todo)}] {f['system']} / {f['id']} ({f['slice']})")
        print(f"QUESTION : {f['input']}\nEXPECTED : {f['expected']}\nANSWER   : {f['actual']}")
        print(f"JUDGE    : {f['judge_reason']}")
        print(menu)
        hint = f" [{f['suggested']}]" if f.get("suggested") else ""
        while True:
            choice = input_fn(f"  category{hint}: ").strip().lower()
            if choice == "q":
                path.write_text(json.dumps(failures, indent=2, ensure_ascii=False))
                return 0
            if choice in KEYS:
                f["category"] = KEYS[choice]
                break
            if choice == "" and f.get("suggested"):
                f["category"] = f["suggested"]
                break
        f["note"] = input_fn("  why it failed / which fix helps (optional): ").strip()
        path.write_text(json.dumps(failures, indent=2, ensure_ascii=False))
    return 0


def report(path: Path, examples: int = 3) -> str:
    failures = json.loads(path.read_text())
    tagged = [f for f in failures if f.get("category")]
    systems = sorted({f["system"] for f in failures})
    counts: dict[str, Counter] = defaultdict(Counter)
    for f in tagged:
        counts[f["category"]][f["system"]] += 1

    lines = [f"# Error analysis ({len(tagged)}/{len(failures)} failures tagged)", "",
             "| Failure category | " + " | ".join(systems) + " |",
             "| --- |" + " --- |" * len(systems)]
    for key in CATEGORIES:
        if counts[key]:
            label = CATEGORIES[key].split(":")[0]
            lines.append(f"| {label} | " + " | ".join(str(counts[key][s]) for s in systems) + " |")
    by_slice: dict[str, Counter] = defaultdict(Counter)
    for f in tagged:
        by_slice[f.get("slice") or "unknown"][f["category"]] += 1
    if by_slice:
        lines += ["", "Most common failure per slice:", ""]
        for sl, c in sorted(by_slice.items()):
            cat, n = c.most_common(1)[0]
            lines.append(f"- {sl}: {CATEGORIES[cat].split(':')[0]} ({n})")
    noted = [f for f in tagged if f.get("note")][:examples]
    if noted:
        lines += ["", "## Worked examples", ""]
        for f in noted:
            lines += [f"**{f['id']} ({f['system']}, {CATEGORIES[f['category']].split(':')[0]})**", "",
                      f"- Question: {f['input']}", f"- Answer: {f['actual']}",
                      f"- Why it failed and what helps: {f['note']}", ""]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--file", default=str(DEFAULT_FILE))
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("experiment")
    e.add_argument("--systems", nargs="*", default=["gptoss20b-minimal", "gptoss120b-default"])
    sub.add_parser("tag")
    r = sub.add_parser("report")
    r.add_argument("--examples", type=int, default=3)
    args = p.parse_args(argv)
    path = Path(args.file)
    if args.cmd == "export":
        n = len(export(Path(args.experiment), args.systems, path))
        print(f"{n} failures written to {path}")
        return 0
    if args.cmd == "tag":
        return tag(path)
    print(report(path, args.examples))
    return 0


if __name__ == "__main__":
    sys.exit(main())
