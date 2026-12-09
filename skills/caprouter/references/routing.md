# CapRouter Routing Reference

The entry contract lives in `../SKILL.md`. This file is loaded only when routing details are needed.

## Pipeline

1. `caprouter scan` builds `registry.json` from local skills, plugins, CLI agents and project markers.
2. `caprouter route --need "..." --capability retrieve --domain research --top 5` returns top-k candidates.
3. `caprouter plan check --file plan.json` rejects brief/contract conflicts.
4. `caprouter run --plan plan.json` creates a run folder and a dispatch table (Phase 0: dry-run only).

## Filters

- `--capability`: retrieve / analyze / generate / transform / verify / format / design / operate_gui / decide / orchestrate.
- `--domain`: research / literature / office / design / engineering / media / writing / meta / general.
- `caprouter eval` measures top-1/top-k and context reduction. Dev cases are for tuning; held-out cases are for honest estimates.

## Defaults

- `min_score` is low (0.05); capability and domain filters do most of the pruning.
- Meta bundles (`meta/_bundles`) and old `demo-superagent-*` skills are excluded from routing by default.
- If nothing matches, the node should fall back to an available CLI agent rather than forcing a wrong skill.

## Rules of thumb

- One node, one output contract.
- Split retrieve and generate; do not ask one node to return URLs and a full report.
- Prefer a specialized skill when the domain is clear; otherwise let the CLI agent execute with its base capabilities.

## Composite tasks (moved out of SKILL.md)

A multi-part task needs more than one capability. `capability_search(task)` now
splits a composite sentence on clause boundaries and action intents, and returns
`plans` (one per subtask, each with its own decision and candidates),
`selected_ids` and `recommended`. Use every id in `selected_ids`, not just the
first. Callers can still split explicitly with `capability_search(needs=[...])`.
Do not stop after the first capability.

An abstaining subtask is never recommended: it appears only under `review`, so
read `capability_list_gaps` instead of forcing a pick. In a multi-capability
plan, a subtask that explicitly names a role may select the best same-role
candidate instead of abstaining on a near-tie.

## Knowledge base (moved out of SKILL.md)

Documents under `<workspace>/knowledge/` (or `knowledge_roots` in the config) are
indexed as capabilities with `type="knowledge"`, one entry per file, grouped by
folder into `domain`. Search them with `capability_search(task,
types=["knowledge"])`; `capability_invoke(id)` returns the document body. There
is no separate tool. Only text formats are indexed (`.md .txt .rst .adoc .org
.csv .log .json`), up to 200 KB per file and 2000 files per root.

## Install and card (moved out of SKILL.md)

`install --source <dir|zip> --approve` copies files, never runs them. Cards:
`capability draft --id <id>`, then `--apply` after human review.
