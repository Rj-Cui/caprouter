# CapRouter

Local capability ledger for AI agents: index the skills, plugins, projects, MCP servers,
CLI agents and knowledge documents already on your machine, then route a task to the right
capability, invoke it, verify the result and record the outcome — over MCP or a
zero-dependency CLI.

Version 0.8.0. No third-party Python dependencies; Python 3.11+.

## The problem

An agent host usually has hundreds of local capabilities and no reliable way to choose.
Skills are named in many languages, the same skill exists in several copies, some belong to
another host, and a tool call that "looks right" is not proof that it worked. Ad-hoc
directory scans and prompt names do not scale.

CapRouter keeps a local registry with deterministic routing and evidence:

- **Deterministic**, no model call in the default path: BM25 + cross-language term
  normalisation + intent tags + host loadability.
- **Abstains when uncertain** instead of forcing a wrong pick; every result carries
  confidence, margin, coverage and the reasons behind a match.
- **Multi-capability by design**: one composite task returns one plan per subtask and a flat
  `selected_ids` list; the caller uses every selected capability, not just the first.
- **Verification is separate from generation**: `capability_verify` runs deterministic
  acceptance checks on the artifact.

## Quickstart

```bash
# 1. Create a workspace and scan the configured capability roots
python bin/caprouter.py init --workspace D:/CapRouter/workspace

# 2. Search
python bin/caprouter.py capability search --workspace D:/CapRouter/workspace \
  --need "给小说做去AI味润色" --top 3 --json

# 3. Composite task: one call, one plan per capability
python bin/caprouter.py capability search --workspace D:/CapRouter/workspace --json \
  --need "写二战科幻小说，做完去AI味润色，并核对史实"

# 4. MCP server (stdio)
python bin/caprouter.py mcp --workspace D:/CapRouter/workspace --tools core --host cherry

# 5. Health check
python bin/caprouter.py doctor --workspace D:/CapRouter/workspace
```

Point the host at `bin/caprouter.py mcp --workspace <workspace> --tools core --host <host>`.
`--tools core` exposes the ten host-facing tools; `--tools full` exposes all twenty for
debugging and power users.

## Multi-capability routing

A composite task used to stop at the first capability. `capability_search` now splits a
composite sentence on clause boundaries and action intents (write / transform / verify /
retrieve / analyze / format / design) and returns:

```json
{
  "plans": [
    {"need": "写一部二战科幻小说", "intent": "generate",
     "decision": "select", "selected": {"id": "skill:archive"}},
    {"need": "写完做去AI味润色", "intent": "transform",
     "decision": "select", "selected": {"id": "skill:deslop-router"}},
    {"need": "核对雷马根大桥的史实", "intent": "verify",
     "decision": "select", "selected": {"id": "skill:veriresearch"}}
  ],
  "selected_ids": ["skill:archive", "skill:deslop-router", "skill:veriresearch"],
  "review": []
}
```

Use every id in `selected_ids`, each for its own subtask. Callers that already split the
task can keep using `capability_search(needs=[...])`. An abstaining subtask never appears in
`selected_ids`; it is listed under `review`. Inside a multi-capability plan, a subtask that
explicitly names a role may select the best same-role candidate instead of abstaining on a
near-tie between two interchangeable capabilities.

Default cross-language mode is `two-stage`: candidates are ranked on the user's own words
first, then widened with the bilingual glossary. This fixed the 0.7.3 regression where the
single-stage mode saturated every score at 1.0 and abstained on normal queries.

## Performance

Measured on a 200-entry local registry (Windows, Python 3.11), same workspace and same
queries, old 0.7.3 code versus this version:

| Path | 0.7.3 | 0.8.0 | Speedup |
|---|---|---|---|
| `route()`: BM25 over the registry | 9.9 ms | 0.067 ms | **148×** |
| `search_capabilities()`, repeated need | 10.6 ms | 0.040 ms | **265×** |
| `search_capabilities()`, first-seen need | 11.3 ms | ~1.6 ms | ~7× |
| MCP `capability_search` call | 13.5 ms | 0.37 ms | **37×** |
| Registry scan (208-entry library) | ~3.0 s (0.7.3 patch) | ~0.5 s | ~6× |

The route engine no longer rebuilds token counts, document frequencies or normalised text
per query: a precomputed index is cached per registry generation, and a search result is
memoised between file changes. A first-seen query still pays the BM25 scoring cost; a
repeated one is effectively free. Numbers are machine-specific — re-run the benchmark on
your own registry before quoting them.

## MCP tools

Core profile (10): `capability_search`, `capability_get`, `capability_invoke`,
`capability_probe`, `capability_probe_record`, `capability_verify`,
`capability_record_outcome`, `capability_list_gaps`, `capability_install`,
`capability_uninstall`.

Full profile adds: `capability_record_gap`, `capability_probe_report`,
`capability_card_draft`, `capability_discover`, `capability_versions`,
`capability_health`, `capability_duplicates`, `capability_lock`, `capability_drift`,
`capability_deps`.

## CLI

49 subcommands, grouped by job (run `caprouter <command> -h` for flags):

- **Registry**: `init`, `scan`, `scan-projects`, `bootstrap`, `review`, `migrate`,
  `unmanaged`, `adopt`, `installed`, `versions`, `update`, `duplicates`
- **Routing**: `route`, `eval`, `plan check`, `run` (dry-run), `host`, `hook`
- **Capability bus**: `capability search|get|invoke|verify|outcome|gap|gaps|probe|probe-record|probe-report|draft`
- **Evidence**: `verify`, `health`, `status`, `agents`, `audit`, `runs`, `doctor`
- **Lifecycle**: `install`, `uninstall`, `rollback`, `backup-skill`, `backups`, `backup`, `restore`, `trash`, `prune`
- **Integrity**: `lock`, `drift`, `deps`, `pipeline list|plan|run|verify|outcome`
- **Knowledge and synthesis**: `synthesize propose|list|refine|approve|improve`, `dashboard`
- **Remote and MCP**: `discover`, `fetch`, `vendor`, `quarantine list|clean`, `mcp`, `mcp-list`, `setup`, `state`

## How routing works

1. `scan` walks the configured skill/plugin/project roots, reads `SKILL.md` frontmatter and
   local metadata, fingerprints each skill by its `SKILL.md`, filters backup/audit artifacts,
   collapses duplicate copies, and writes `.caprouter/registry.json`.
2. Each entry is indexed as name (×3) + keywords (×2) + description + capability tags +
   relative path, with Chinese bigrams and English word tokens.
3. A query is normalised through a curated Chinese↔English glossary (`设计→design`,
   `核查→verify`, `去AI味→deslop` ...), filtered by type/domain/capability/path rules, scored
   with BM25 and boosted by exact name/keyword/segment/modality/intent matches.
4. The top candidates are re-scored with Card evidence: probe status, recorded success rate,
   examples and negative-description penalties. Decision thresholds (`min_confidence`,
   `min_margin`, `min_coverage`) produce `select` or `abstain`.
5. Host awareness annotates every candidate (`loadable`, `owner_host`, `reason`) and prefers
   candidates the current host can load, keeping `selected_original` for review.

## Verification, probes and install

- `capability_verify` checks a file or text against acceptance criteria (file exists, format,
  counts, claims, hashes) without an LLM.
- `capability_probe` runs deterministic static checks, then host-executed behavioural probes;
  `capability_probe_record` backfills real host results as evidence.
- `capability_install` previews and installs a local skill/plugin/project from a directory or
  ZIP (never executes it); `.caprouter/installed/` is the managed root; uninstall/rollback keep
  versions under `.caprouter/installed/.trash/`.
- Knowledge documents under `<workspace>/knowledge/` or `knowledge_roots` are indexed as
  `type=knowledge` entries and searchable with `types=["knowledge"]`.

## Security

- Local by default. Network access is opt-in (`discover --allow-network`); quarantined
  downloads are never executed.
- Prompt-mode invocation returns the path of a file inside a trusted root; command-mode
  execution requires an explicit Card `permissions` block with `shell=true` and an approval
  flag on every call.
- The MCP server is read-only for registry data unless a write tool is called.

## Development

```bash
python -m unittest discover -s tests     # 486 tests
python bin/caprouter.py doctor --workspace <workspace>
python bin/caprouter.py eval --workspace <workspace> --cases eval/cases.json
```

Release packaging is driven by `release.ps1`; the source tree is also a DSH bundle via
`package.json` + `cordis.patch.yml`.

## License

MIT.
