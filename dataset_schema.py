#!/usr/bin/env python3
"""Schema and validator for dataset.json (see DATASET.md for the field reference).

Usage:
    python3 dataset_schema.py [path]     # default path: dataset.json

Prints a slice x split summary and any validation errors; exits 1 if there are errors.
"""

import json
import sys
from collections import Counter

SLICES = (
    "easy_factual",
    "hard_factual",
    "multi_step",
    "code_explanation",
    "false_premise",
    "unanswerable",
    "instruction_following",
    "domain_rag",
)

SPLITS = ("dev", "test")
DIFFICULTIES = ("easy", "medium", "hard")

# Every item must have these fields, with these types.
REQUIRED_FIELDS = {
    "id": str,
    "slice": str,
    "split": str,
    "input": str,
    "expected": str,
    "must_include": list,
    "must_not_say": list,
    "answerable": bool,
    "source": str,
    "difficulty": str,
    "tags": list,
}

OPTIONAL_FIELDS = {
    "context": str,        # domain_rag only (and always there)
    "format_rules": dict,  # instruction_following only (and always there)
    "must_pass": bool,     # CI regression gate
}

# Allowed keys of format_rules and the type of each value.
# Bullets are lines starting with "-", "*" or "•".
FORMAT_RULE_KEYS = {
    "exact_bullets": int,
    "max_bullets": int,
    "max_words": int,
    "max_sentences": int,
    "must_include_words": list,   # list[str]
    "forbidden_words": list,      # list[str]
    "all_lowercase": bool,
    "no_commas": bool,
    "starts_with": str,
    "ends_with": str,
    "json": bool,
}

MAX_MUST_INCLUDE = 3


def _type_ok(value, expected_type) -> bool:
    # bool is a subclass of int; don't let True pass as an int (or vice versa).
    if expected_type is int:
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, expected_type)


def _is_str_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) and x.strip() for x in value)


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def _check_format_rules(label: str, rules: dict) -> list[str]:
    errors = []
    if not rules:
        errors.append(f"{label}: format_rules is empty")
    for key, value in rules.items():
        if key not in FORMAT_RULE_KEYS:
            errors.append(f"{label}: unknown format_rules key '{key}' "
                          f"(allowed: {', '.join(FORMAT_RULE_KEYS)})")
            continue
        want = FORMAT_RULE_KEYS[key]
        if not _type_ok(value, want):
            errors.append(f"{label}: format_rules['{key}'] must be {want.__name__}, "
                          f"got {type(value).__name__}")
            continue
        if want is int and value < 0:
            errors.append(f"{label}: format_rules['{key}'] must be >= 0")
        if want is list and (not value or not _is_str_list(value)):
            errors.append(f"{label}: format_rules['{key}'] must be a non-empty list of strings")
        if want is str and not value:
            errors.append(f"{label}: format_rules['{key}'] must be a non-empty string")
    if "exact_bullets" in rules and "max_bullets" in rules:
        errors.append(f"{label}: format_rules has both exact_bullets and max_bullets")
    return errors


def validate(items) -> list[str]:
    """Return a list of human-readable problems; an empty list means the dataset is valid."""
    if not isinstance(items, list):
        return ["dataset must be a JSON list of items"]

    errors: list[str] = []
    seen_ids: dict[str, int] = {}
    inputs_by_split: dict[str, dict[str, str]] = {s: {} for s in SPLITS}

    for idx, it in enumerate(items):
        if not isinstance(it, dict):
            errors.append(f"item #{idx}: must be an object, got {type(it).__name__}")
            continue
        label = f"item #{idx} ({it.get('id', '?')})"

        # required fields and types
        for field, ftype in REQUIRED_FIELDS.items():
            if field not in it:
                errors.append(f"{label}: missing required field '{field}'")
            elif not _type_ok(it[field], ftype):
                errors.append(f"{label}: field '{field}' must be {ftype.__name__}, "
                              f"got {type(it[field]).__name__}")
        for field, ftype in OPTIONAL_FIELDS.items():
            if field in it and not _type_ok(it[field], ftype):
                errors.append(f"{label}: field '{field}' must be {ftype.__name__}, "
                              f"got {type(it[field]).__name__}")
        unknown = set(it) - set(REQUIRED_FIELDS) - set(OPTIONAL_FIELDS)
        if unknown:
            errors.append(f"{label}: unknown field(s) {sorted(unknown)}")

        # ids
        iid = it.get("id")
        if isinstance(iid, str):
            if not iid.strip():
                errors.append(f"{label}: id is empty")
            elif iid in seen_ids:
                errors.append(f"{label}: duplicate id '{iid}' (first used by item #{seen_ids[iid]})")
            else:
                seen_ids[iid] = idx

        # enums
        slice_ = it.get("slice")
        if isinstance(slice_, str) and slice_ not in SLICES:
            errors.append(f"{label}: unknown slice '{slice_}'")
        split = it.get("split")
        if isinstance(split, str) and split not in SPLITS:
            errors.append(f"{label}: split must be one of {SPLITS}, got '{split}'")
        diff = it.get("difficulty")
        if isinstance(diff, str) and diff not in DIFFICULTIES:
            errors.append(f"{label}: difficulty must be one of {DIFFICULTIES}, got '{diff}'")

        # text fields
        for field in ("input", "expected", "source"):
            if isinstance(it.get(field), str) and not it[field].strip():
                errors.append(f"{label}: '{field}' is empty")

        # rubric lists
        mi = it.get("must_include")
        if isinstance(mi, list):
            if not mi:
                errors.append(f"{label}: must_include is empty (needs 1-{MAX_MUST_INCLUDE} facts)")
            elif len(mi) > MAX_MUST_INCLUDE:
                errors.append(f"{label}: must_include has {len(mi)} entries (max {MAX_MUST_INCLUDE})")
            if not _is_str_list(mi):
                errors.append(f"{label}: must_include must contain only non-empty strings")
        mns = it.get("must_not_say")
        if isinstance(mns, list) and not _is_str_list(mns):
            errors.append(f"{label}: must_not_say must contain only non-empty strings")
        tags = it.get("tags")
        if isinstance(tags, list) and not all(isinstance(t, str) for t in tags):
            errors.append(f"{label}: tags must contain only strings")

        # slice-specific fields
        if "context" in it and slice_ != "domain_rag":
            errors.append(f"{label}: 'context' is only allowed on domain_rag items")
        if slice_ == "domain_rag":
            ctx = it.get("context")
            if not isinstance(ctx, str) or not ctx.strip():
                errors.append(f"{label}: domain_rag items need a non-empty 'context'")
        if "format_rules" in it and slice_ != "instruction_following":
            errors.append(f"{label}: 'format_rules' is only allowed on instruction_following items")
        if slice_ == "instruction_following":
            rules = it.get("format_rules")
            if not isinstance(rules, dict):
                errors.append(f"{label}: instruction_following items need a 'format_rules' object")
            else:
                errors.extend(_check_format_rules(label, rules))
        if slice_ == "unanswerable" and it.get("answerable") is not False:
            errors.append(f"{label}: unanswerable items must have answerable: false")

        # dev/test leakage
        inp = it.get("input")
        if isinstance(inp, str) and split in SPLITS:
            inputs_by_split[split].setdefault(_norm(inp), str(iid))

    for key, dev_id in inputs_by_split["dev"].items():
        test_id = inputs_by_split["test"].get(key)
        if test_id is not None:
            errors.append(f"identical input appears in dev ({dev_id}) and test ({test_id})")

    return errors


def summary(items) -> dict:
    """Counts by slice x split, plus totals: {"by_slice": {slice: {"dev": n, "test": n, "total": n}}, ...}."""
    counts = Counter()
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict):
            counts[(it.get("slice"), it.get("split"))] += 1
    slices = list(SLICES) + sorted({s for s, _ in counts if s not in SLICES}, key=str)
    by_slice = {}
    for s in slices:
        row = {sp: counts[(s, sp)] for sp in SPLITS}
        row["total"] = sum(n for (sl, _), n in counts.items() if sl == s)
        if row["total"] or s in SLICES:
            by_slice[s] = row
    return {
        "by_slice": by_slice,
        "by_split": {sp: sum(n for (_, p), n in counts.items() if p == sp) for sp in SPLITS},
        "total": sum(counts.values()),
        "must_pass": sum(1 for it in items if isinstance(it, dict) and it.get("must_pass") is True)
                     if isinstance(items, list) else 0,
    }


def _print_summary(s: dict) -> None:
    print(f"{'slice':<24}{'dev':>6}{'test':>6}{'total':>7}")
    for name, row in s["by_slice"].items():
        print(f"{str(name):<24}{row['dev']:>6}{row['test']:>6}{row['total']:>7}")
    print(f"{'TOTAL':<24}{s['by_split']['dev']:>6}{s['by_split']['test']:>6}{s['total']:>7}")
    print(f"must_pass items: {s['must_pass']}")


def main(argv: list[str]) -> int:
    path = argv[1] if len(argv) > 1 else "dataset.json"
    try:
        with open(path, encoding="utf-8") as f:
            items = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"Could not load {path}: {e}")
        return 1
    _print_summary(summary(items))
    errors = validate(items)
    if errors:
        print(f"\n{len(errors)} error(s):")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("\nNo errors.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
