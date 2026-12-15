#!/usr/bin/env python3
"""Check that Groq still serves every model this project names.

    python check_models.py            # table of configured models; exit 1 if any is gone
    python check_models.py --probe    # also send each model a 1-token request with its params
    python check_models.py --json     # machine-readable

Models are collected from config.py (target and judges), systems.py (systems and
ablations, including judge overrides) and agreement.py (judge setups). The list of served
models comes from Groq's models endpoint, so this needs GROQ_API_KEY. Runs weekly in CI
(.github/workflows/model-check.yml): providers retire models with a few months' notice
(console.groq.com/docs/deprecations), and a retired model fails every eval run.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict


def configured_models() -> dict[str, list[str]]:
    """Map model id -> where it is used."""
    import agreement
    import config
    import systems

    used: dict[str, list[str]] = defaultdict(list)
    used[config.TARGET_MODEL].append("config.TARGET_MODEL")
    used[config.JUDGE_MODEL].append("config.JUDGE_MODEL")
    used[config.SAME_FAMILY_JUDGE].append("config.SAME_FAMILY_JUDGE")
    for s in systems.SYSTEMS + systems.ABLATIONS:
        if s.model:
            used[s.model].append(f"systems:{s.id}")
        judge = s.overrides.get("judge_model")
        if judge:
            used[judge].append(f"systems:{s.id} (judge)")
    for name, setup in agreement.SETUPS.items():
        used[setup["judge_model"]].append("agreement judge setups")
    return {m: sorted(set(v)) for m, v in sorted(used.items())}


def served_models() -> set[str]:
    from llm_client import get_client

    return {m.id for m in get_client().models.list().data}


def check(configured: dict[str, list[str]], served: set[str]) -> list[dict]:
    return [{"model": m, "available": m in served, "used_by": where} for m, where in configured.items()]


def probe(rows: list[dict]) -> None:
    """Send each served model a 1-token request with its MODEL_PARAMS (e.g. reasoning_effort).

    A model can still be listed yet reject a parameter we send; that would make every judge
    call a "scorer error" instead of failing fast, so the weekly check catches it here.
    """
    from llm_client import RateLimitExhausted, chat

    for r in rows:
        if not r["available"]:
            continue
        try:
            chat(r["model"], [{"role": "user", "content": "Say OK."}], max_tokens=16, cache=None,
                 sleep=lambda s: None)
        except RateLimitExhausted:
            # Out of quota is not "retired": the model is listed, so keep it available.
            r["note"] = "not probed: rate limit reached"
        except Exception as exc:  # noqa: BLE001 - report whatever the provider said
            r["available"] = False
            r["error"] = str(exc)[:200]


def render(rows: list[dict]) -> str:
    missing = [r for r in rows if not r["available"]]
    head = ("**All configured models are available on Groq.**" if not missing else
            f"**{len(missing)} configured model(s) are not usable on Groq.** Replace them in "
            "config.py / systems.py / agreement.py; see console.groq.com/docs/deprecations for successors.")
    lines = ["# Model availability", "", head, "", "| Model | Available | Used by |", "| --- | --- | --- |"]
    for r in rows:
        status = ("yes" + (f" ({r['note']})" if r.get("note") else "")) if r["available"] else ("**NO** (" + r["error"] + ")" if r.get("error") else "**NO**")
        lines.append(f"| `{r['model']}` | {status} | {', '.join(r['used_by'])} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--json", action="store_true")
    p.add_argument("--probe", action="store_true", help="Also send each model a 1-token request")
    p.add_argument("--summary", default=os.environ.get("GITHUB_STEP_SUMMARY"),
                   help="Append the markdown report here")
    args = p.parse_args(argv)
    if not os.environ.get("GROQ_API_KEY"):
        print("GROQ_API_KEY is not set; the model check needs it.")
        return 1
    rows = check(configured_models(), served_models())
    if args.probe:
        probe(rows)
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        markdown = render(rows)
        print(markdown)
        if args.summary:
            with open(args.summary, "a", encoding="utf-8") as fh:
                fh.write(markdown)
    for r in rows:
        if not r["available"]:
            print(f"::error::Model {r['model']} is not served by Groq (used by: {', '.join(r['used_by'])})")
    return 0 if all(r["available"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
