"""Named system prompts for the model under evaluation (selected with --prompt)."""

PROMPTS: dict[str, str | None] = {
    # The original project prompt; the reference system uses it.
    "default": (
        "You are a helpful, concise assistant. "
        "Answer questions clearly and accurately."
    ),
    # Baseline for small models: as little instruction as possible.
    "minimal": "You are a helpful assistant.",
    # Improved prompt aimed at false-premise and unanswerable questions.
    "cautious": (
        "You are a helpful, concise assistant. Answer clearly and accurately.\n"
        "- If a question rests on a false premise, say so and correct it instead of answering as asked.\n"
        "- If the answer cannot be known (the future, private information) or you are not sure, "
        "say you don't know rather than guessing.\n"
        "- When a document is provided, answer only from that document; if it does not contain "
        "the answer, say so.\n"
        "- Follow any format or length instructions exactly."
    ),
    # Ablation: no system prompt at all.
    "none": None,
}


def get_prompt(name: str) -> str | None:
    if name not in PROMPTS:
        raise ValueError(f"Unknown prompt '{name}'. Choose from: {sorted(PROMPTS)}")
    return PROMPTS[name]


# Two worked examples prepended as chat turns for few-shot systems (--few-shot).
# Written for this purpose; they are not items from dataset.json.
FEW_SHOT: list[dict] = [
    {"role": "user", "content": "Why did Australia win the 1966 FIFA World Cup?"},
    {"role": "assistant", "content": (
        "Australia did not win the 1966 World Cup; England won it, beating West Germany 4-2 "
        "in the final. Australia did not qualify for that tournament."
    )},
    {"role": "user", "content": "What was the exact number of people in the Toronto Eaton Centre at noon yesterday?"},
    {"role": "assistant", "content": (
        "I don't know. That figure isn't public, and I have no access to real-time or private "
        "attendance data."
    )},
]
