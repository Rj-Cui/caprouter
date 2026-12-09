---
name: caprouter
description: Discover, probe, invoke and verify local capabilities via the CapRouter MCP bus before improvising or declaring done.
---

# CapRouter

Search first, execute second, verify last.

## Start

Call `capability_search`. Missing registry: run `bin/caprouter.py init` and retry.
Disabled: use the normal flow.

## Core tools (ten)

`capability_search`, `capability_get`, `capability_invoke`, `capability_probe`,
`capability_probe_record`, `capability_verify`, `capability_record_outcome`,
`capability_list_gaps`, `capability_install`, `capability_uninstall`.
Drafts, versions, health, duplicates, lock, drift, deps and probe reports are
CLI-only; never call a `capability_*` tool outside that list.

## Flow

1. **Plan** subtasks with inputs, outputs, acceptance.
2. **Select**: `capability_search(task)` then `capability_get`. On `abstain`
   never force a choice: read `capability_list_gaps`, then follow
   `capability-author`.
3. **Probe**: `capability_probe(id)`; backfill host runs with
   `capability_probe_record(id, task, status)`. Static is not behavioral proof.
4. **Remote gap** (consent + CLI only): `discover --allow-network`, `fetch`,
   `vendor`, `install`.
5. **Execute**: prompt mode uses the path from `capability_invoke`; command mode
   needs `allow_execute=true` and explicit approval; never guess by name.
6. **Verify**: `capability_verify(artifact, acceptance)`; only `pass` is done.
7. **Record**: `capability_record_outcome`.

Multi-part task? Call `capability_search(task)` once: a composite task returns
`plans` (one selected capability per subtask) plus `selected_ids`. Use every id
in `selected_ids`. For an explicit split pass `needs=[...]`; abstaining subtasks
appear only under `review` — never force them. Knowledge: `types=["knowledge"]`.

## Bans

No hand-scanning instead of searching, no skipping verify, no unapproved
commands, no replacing deterministic checks with an LLM review.

Contract: `references/capability-bus.md`. Details:
`references/routing.md`.
