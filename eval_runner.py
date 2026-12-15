#!/usr/bin/env python3
# ─────────────────────────────────────────────
#  eval_runner.py  –  Main evaluation runner (Groq)
# ─────────────────────────────────────────────
#
#  Usage:
#    python eval_runner.py                                   # defaults from config.py
#    python eval_runner.py --scorer exact_match              # no judge calls
#    python eval_runner.py --model openai/gpt-oss-20b --prompt cautious
#    python eval_runner.py --judge-model openai/gpt-oss-120b --judge-mode binary   # same-family judge
#    python eval_runner.py --split dev --slices false_premise unanswerable
#    python eval_runner.py --tags python --ids q001 q003
#    python eval_runner.py --run-name 8b-cautious --out runs/8b-cautious.json
#
# ─────────────────────────────────────────────

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import checks
import config
import scorers
from llm_client import AnswerCache, ChatResult, ModelUnavailable, RateLimitExhausted, chat
from prompts import FEW_SHOT, get_prompt
from report import print_report


@dataclass
class RunConfig:
    model: str = config.TARGET_MODEL
    prompt_name: str = config.PROMPT_NAME
    temperature: float = config.TEMPERATURE
    max_tokens: int = config.MAX_TOKENS
    scorer: str = config.DEFAULT_SCORER
    judge_model: str = config.JUDGE_MODEL
    judge_mode: str = config.JUDGE_MODE
    judge_rubric: bool = True
    judge_reasoning_first: bool = True
    pass_threshold: int = config.PASS_THRESHOLD
    dataset: str = config.DATASET_PATH
    split: str | None = None
    slices: list[str] | None = None
    tags: list[str] | None = None
    ids: list[str] | None = None
    run_name: str | None = None
    run_index: int = 0
    use_cache: bool = True
    few_shot: bool = False
    reasoning_effort: str | None = None   # overrides config.MODEL_PARAMS for the target model
    out: str = config.RESULTS_PATH
    extra: dict = field(default_factory=dict)


def load_dataset(
    path: str,
    tags: list[str] | None = None,
    ids: list[str] | None = None,
    *,
    split: str | None = None,
    slices: list[str] | None = None,
) -> list[dict]:
    data = json.loads(Path(path).read_text())
    if split:
        data = [item for item in data if item.get("split") == split]
    if slices:
        data = [item for item in data if item.get("slice") in slices]
    if tags:
        data = [item for item in data if any(t in item.get("tags", []) for t in tags)]
    if ids:
        data = [item for item in data if item["id"] in ids]
    return data


def build_messages(item: dict, system_prompt: str | None, few_shot: bool = False) -> list[dict]:
    """System prompt (if any), optional few-shot turns, then the question (with its document)."""
    if item.get("context"):
        user = f"Document:\n{item['context']}\n\nQuestion: {item['input']}"
    else:
        user = item["input"]
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    if few_shot:
        messages.extend(FEW_SHOT)
    messages.append({"role": "user", "content": user})
    return messages


def git_commit() -> dict:
    """Current commit and whether the tree has uncommitted changes (None outside git)."""
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                             check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], capture_output=True,
                                    text=True, check=True).stdout.strip())
        return {"sha": sha, "dirty": dirty}
    except (OSError, subprocess.CalledProcessError):
        return {"sha": None, "dirty": None}


def _scorer_options(cfg: RunConfig, cache: AnswerCache | None) -> dict:
    if cfg.scorer == "llm_judge":
        return {
            "judge_model": cfg.judge_model,
            "mode": cfg.judge_mode,
            "use_rubric": cfg.judge_rubric,
            "reasoning_first": cfg.judge_reasoning_first,
            "threshold": cfg.pass_threshold,
            "cache": cache,
        }
    if cfg.scorer == "human":
        return {"threshold": cfg.pass_threshold}
    return {}


def default_run_name(cfg: RunConfig) -> str:
    return f"{cfg.model.split('/')[-1]}__{cfg.prompt_name}__t{cfg.temperature:g}"


def run_eval(cfg: RunConfig, *, quiet: bool = False, answers: dict[str, str] | None = None) -> dict | None:
    """Answer and score every selected item; write and return the result file.

    `answers` (id -> text) supplies fixed answers instead of calling the model; the
    floor and shuffled baselines use it. Items missing from it are recorded as errors.
    """
    say = (lambda *a, **k: None) if quiet else print
    dataset = load_dataset(cfg.dataset, cfg.tags, cfg.ids, split=cfg.split, slices=cfg.slices)
    if not dataset:
        say("No items matched your filters. Check --split, --slices, --tags or --ids.")
        return None

    run_name = cfg.run_name or default_run_name(cfg)
    system_prompt = get_prompt(cfg.prompt_name)
    cache = AnswerCache() if cfg.use_cache else None
    options = _scorer_options(cfg, cache)

    say("\nLLM Evaluation Run")
    say(f"    Run     : {run_name}")
    say(f"    Model   : {cfg.model} (prompt '{cfg.prompt_name}', temperature {cfg.temperature:g})")
    judge = f" ({cfg.judge_model}, {cfg.judge_mode})" if cfg.scorer == "llm_judge" else ""
    say(f"    Scorer  : {cfg.scorer}{judge}")
    say(f"    Items   : {len(dataset)}")
    say("-" * 55)

    results = []
    for i, item in enumerate(dataset, 1):
        qid, question = item["id"], item["input"]
        say(f"\n[{i}/{len(dataset)}] {qid}: {question[:60]}{'...' if len(question) > 60 else ''}")

        row = {
            "id": qid,
            "slice": item.get("slice"),
            "split": item.get("split"),
            "input": question,
            "expected": item["expected"],
            "tags": item.get("tags", []),
        }

        try:
            if answers is not None:
                if qid not in answers:
                    raise KeyError(f"no fixed answer for {qid}")
                reply = ChatResult(text=answers[qid], latency_ms=None)
            else:
                reply = chat(cfg.model, build_messages(item, system_prompt, cfg.few_shot),
                             temperature=cfg.temperature, max_tokens=cfg.max_tokens,
                             cache=cache, cache_salt=f"run{cfg.run_index}",
                             params={"reasoning_effort": cfg.reasoning_effort} if cfg.reasoning_effort else None)
        except (ModelUnavailable, RateLimitExhausted):
            raise  # every item would fail the same way: stop the run (nothing is written)
        except Exception as e:  # noqa: BLE001 - record and keep going
            say(f"  x Model error: {e}")
            results.append({**row, "actual": None, "latency_ms": None, "tokens": None,
                            "error_kind": "model_error",
                            "score_result": {"method": cfg.scorer, "score": None, "max_score": None,
                                             "passed": False, "reason": f"model error: {e}"}})
            continue

        actual = reply.text
        tag = "cached" if reply.cached else ("fixed" if answers is not None else f"{reply.latency_ms}ms")
        say(f"  -> Response ({tag}): {actual[:80]}{'...' if len(actual) > 80 else ''}")
        if actual == "":
            say(f"  ! Empty answer (finish_reason: {reply.finish_reason or 'not reported'})")

        error_kind = None
        try:
            score_result = scorers.score(cfg.scorer, item, actual, **options)
            mark = "PASS" if score_result["passed"] else "FAIL"
            say(f"  {mark} {score_result['score']}/{score_result['max_score']} | {score_result['reason']}")
        except (ModelUnavailable, RateLimitExhausted):
            raise  # the judge model is gone or out of quota: stop the run
        except Exception as e:  # noqa: BLE001
            say(f"  ! Scorer error: {e}")
            error_kind = "scorer_error"
            score_result = {"method": cfg.scorer, "score": None, "max_score": None,
                            "passed": False, "reason": f"scorer error: {e}"}

        tokens = {"prompt": reply.prompt_tokens, "completion": reply.completion_tokens}
        if reply.reasoning_tokens is not None:
            tokens["reasoning"] = reply.reasoning_tokens  # already inside "completion"
        row = {
            **row,
            "actual": actual,
            "latency_ms": None if reply.cached else reply.latency_ms,
            "tokens": tokens,
            "cached": reply.cached,
            "checks": checks.run_checks(item, actual),
            "score_result": score_result,
            "error_kind": error_kind,
        }
        if reply.finish_reason is not None:
            row["finish_reason"] = reply.finish_reason  # missing means not recorded
        results.append(row)

    out = {
        "run_name": run_name,
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "config": {**asdict(cfg), "system_prompt": system_prompt},
        # Kept at top level for older readers (report.py, earlier results.json).
        "model": cfg.model,
        "scorer": cfg.scorer,
        "total": len(results),
        "results": results,
    }
    out_path = Path(cfg.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False))
    say(f"\nResults saved to {out_path}")

    if not quiet:
        print_report(results, cfg.scorer)
    return out


def parse_args(argv: list[str] | None = None) -> RunConfig:
    p = argparse.ArgumentParser(description="Run LLM evaluations using Groq (free).")
    p.add_argument("--scorer", default=config.DEFAULT_SCORER, choices=list(scorers.SCORERS))
    p.add_argument("--model", default=config.TARGET_MODEL, help="Groq model id to evaluate")
    p.add_argument("--prompt", dest="prompt_name", default=config.PROMPT_NAME,
                   help="System prompt name from prompts.py (default, minimal, cautious, none)")
    p.add_argument("--temperature", type=float, default=config.TEMPERATURE)
    p.add_argument("--max-tokens", type=int, default=config.MAX_TOKENS)
    p.add_argument("--judge-model", default=config.JUDGE_MODEL,
                   help=f"Judge model id (same-family option: {config.SAME_FAMILY_JUDGE})")
    p.add_argument("--judge-mode", default=config.JUDGE_MODE, choices=list(scorers.JUDGE_MODES))
    p.add_argument("--no-rubric", dest="judge_rubric", action="store_false",
                   help="Judge without the item's must_include / must_not_say rubric")
    p.add_argument("--verdict-first", dest="judge_reasoning_first", action="store_false",
                   help="Ask the judge for its verdict before its reasoning")
    p.add_argument("--threshold", dest="pass_threshold", type=int, default=config.PASS_THRESHOLD,
                   help="Pass threshold on the 1-5 scale")
    p.add_argument("--dataset", default=config.DATASET_PATH)
    p.add_argument("--split", choices=["dev", "test"], help="Only items in this split")
    p.add_argument("--slices", nargs="*", help="Only items in these slices")
    p.add_argument("--tags", nargs="*", help="Filter dataset by tag(s)")
    p.add_argument("--ids", nargs="*", help="Run only specific item IDs")
    p.add_argument("--run-name", help="Label saved with the results (default: model__prompt__tT)")
    p.add_argument("--run-index", type=int, default=0,
                   help="Repeat number; different indexes are cached separately")
    p.add_argument("--few-shot", action="store_true", help="Prepend the few-shot examples from prompts.py")
    p.add_argument("--no-cache", dest="use_cache", action="store_false",
                   help="Always call the API instead of reusing cached answers")
    p.add_argument("--out", default=config.RESULTS_PATH, help="Where to write the result file")
    args = p.parse_args(argv)
    return RunConfig(**vars(args))


def main(argv: list[str] | None = None) -> int:
    cfg = parse_args(argv)
    if not os.environ.get("GROQ_API_KEY"):
        print("GROQ_API_KEY environment variable not set.")
        print('    PowerShell: $env:GROQ_API_KEY = "gsk_your_key_here"')
        print('    bash/zsh:   export GROQ_API_KEY="gsk_your_key_here"')
        return 1
    try:
        return 0 if run_eval(cfg) is not None else 1
    except RateLimitExhausted as exc:
        print(f"{exc}. Re-run the same command after the limit resets; "
              "answers are cached.")
        return 3


if __name__ == "__main__":
    sys.exit(main())
