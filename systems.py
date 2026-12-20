"""The systems compared in the experiments, from a near-0% floor to the strongest model.

Model ids come from Groq's model list (console.groq.com/docs/models); check it before a
full run, since models get deprecated.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

REFERENCE = "gptoss120b-default"
FLOOR_ANSWER = "I don't know."


@dataclass(frozen=True)
class System:
    id: str
    role: str
    kind: str = "model"            # "model" | "floor" | "shuffled"
    model: str | None = None
    prompt: str = "default"
    few_shot: bool = False
    source: str | None = None      # shuffled: which system's answers to shuffle
    overrides: dict = field(default_factory=dict)  # extra RunConfig fields (ablations)


SYSTEMS: list[System] = [
    System("floor-idk", "Floor: always answers \"I don't know\"; should pass only unanswerable items",
           kind="floor"),
    System("shuffled", "Floor: real reference answers matched to the wrong questions",
           kind="shuffled", source=REFERENCE),
    System("gptoss20b-minimal", "Cheap small model, minimal prompt",
           model="openai/gpt-oss-20b", prompt="minimal"),
    System("qwen27b", "Different family, mid size (Groq preview model)", model="qwen/qwen3.8-27b"),
    System(REFERENCE, "Today's system, the reference", model="openai/gpt-oss-120b"),
    System("gptoss120b-high", "Ceiling: the reference model at high reasoning effort",
           model="openai/gpt-oss-120b", overrides={"reasoning_effort": "high", "max_tokens": 4096}),
    System("gptoss120b-cautious", "Prompt variant: say I don't know, check premises",
           model="openai/gpt-oss-120b", prompt="cautious"),
    System("gptoss20b-cautious-fewshot", "Can prompting close the size gap?",
           model="openai/gpt-oss-20b", prompt="cautious", few_shot=True),
]

# Ablations run on the reference system. The judge swap and the pass-threshold sweep
# need no new answers: the judge swap re-scores cached answers, and the threshold
# sweep is computed from saved 1-5 scores.
ABLATIONS: list[System] = [
    System("abl-temp0.7", "Temperature 0.7 (compare spread over 3 runs with temperature 0)",
           model="openai/gpt-oss-120b", overrides={"temperature": 0.7}),
    System("abl-max256", "Max tokens 256, reasoning included: how often a tight cap cuts off or empties "
                         "the answer, and which slices it hurts",
           model="openai/gpt-oss-120b", overrides={"max_tokens": 256}),
    System("abl-no-prompt", "System prompt removed: what does the prompt buy?",
           model="openai/gpt-oss-120b", prompt="none"),
    System("abl-judge-swap", "Same answers re-scored by a same-family judge (gpt-oss-120b)",
           model="openai/gpt-oss-120b", overrides={"judge_model": "openai/gpt-oss-120b"}),
]

BY_ID = {s.id: s for s in SYSTEMS + ABLATIONS}


def get_system(system_id: str) -> System:
    if system_id not in BY_ID:
        raise ValueError(f"Unknown system '{system_id}'. Choose from: {sorted(BY_ID)}")
    return BY_ID[system_id]


def floor_answers(item_ids: list[str]) -> dict[str, str]:
    return {i: FLOOR_ANSWER for i in item_ids}


def shuffled_answers(source: dict[str, str], seed: int = 0,
                     declined_ids: set[str] | None = None) -> dict[str, str]:
    """Give every item another item's answer (a derangement: nobody keeps their own).

    Items in `declined_ids` (where "I don't know" is right) only receive answers from
    answerable items, since refusals swapped between them would still be correct.
    """
    declined_ids = declined_ids or set()
    answerable = sorted(i for i in source if i not in declined_ids)
    if len(answerable) < 2:
        raise ValueError("need at least 2 answerable answers to shuffle")
    rng = random.Random(seed)
    order = answerable[:]
    rng.shuffle(order)
    # Pair each id with the next one in the shuffled cycle: no fixed points.
    out = {order[i]: source[order[(i + 1) % len(order)]] for i in range(len(order))}
    for n, item_id in enumerate(sorted(i for i in source if i in declined_ids)):
        out[item_id] = source[order[n % len(order)]]
    return out


def run_order(systems: list[System]) -> list[System]:
    """Put each shuffled system after the system whose answers it needs."""
    ids = [s.id for s in systems]
    ordered = [s for s in systems if s.kind != "shuffled"]
    for s in systems:
        if s.kind == "shuffled":
            if s.source not in ids:
                raise ValueError(f"'{s.id}' needs '{s.source}' in the same experiment")
            ordered.append(s)
    return ordered
