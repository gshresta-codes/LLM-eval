# Slice 7: Error analysis (plan Week 5)

Turns a score into an explanation. You read every failure of the 8B and 70B systems, tag each with one category, and report the counts.

## What changed

`errors.py` has three subcommands:

- **`export runs/<exp>`** pulls the failures of the chosen systems (default: `llama8b-minimal` and `llama70b-default`) into `errors/failures.json`.
  - Each failure gets a first-guess category from its slice and code checks. For example, a format check that fails on the instruction slice suggests "instruction violation".
  - Re-exporting keeps existing tags, including those of systems left out of a later export.
- **`tag`** walks you through untagged failures. Type a number to pick a category, or press Enter to accept the suggestion, then add a note on why it failed and which fix helps. It saves after every answer, and `q` quits.
- **`report`** shows category counts per system, the most common failure per slice, and up to 3 worked examples (the ones with notes).

The categories, from the plan:
1. factual error
2. hallucinated detail
3. accepted false premise
4. over-refusal
5. reasoning slip
6. instruction violation
7. unfaithful to context
8. judge error

## Acceptance criteria

| # | Criterion | Verified by |
|---|---|---|
| 1 | Export includes only failures of the chosen systems, with suggestions | `test_export_only_failures_of_chosen_systems_with_suggestions` |
| 2 | Tagging accepts suggestions or numbers; report counts per system and shows examples | `test_tag_report_and_reexport_keeps_tags` |
| 3 | Re-export keeps tags, even for systems left out of a later export; quitting keeps progress | same, `test_reexport_of_fewer_systems_keeps_other_tags`, `test_quit_saves_progress` |
| 4 | Report works when a row has no slice | `test_report_handles_rows_without_slice` |

Suite on this branch: 142 tests, OK.

## The loop

Each new failure mode becomes 5 to 10 new dataset items for the next version (see Slice 2's datasheet).
