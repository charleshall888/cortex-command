# Backlog System Reference

**For:** Users creating and managing features in the backlog — including preparing items for overnight execution.
**Assumes:** Git and Claude Code are set up.

The backlog is a flat directory of numbered markdown files (`cortex/backlog/NNN-slug.md`). Each file contains YAML frontmatter describing the item, followed by an optional markdown body. The overnight orchestration system reads these files to select work; the `/cortex-backlog:backlog` skill manages them interactively.

Automated write-backs to frontmatter use the `cortex-update-item` console script (installed by `pyproject.toml`). Earlier versions of this doc referenced `python3 cortex_command/backlog/update_item.py …`; that direct invocation is no longer canonical — always invoke via the `cortex-update-item` command.

---

## YAML Frontmatter Schema

Every backlog item uses the following YAML frontmatter contract. Fields listed as required must be present; optional fields default to `null` or `[]` when absent.

| Field | Type | Required | Values / Notes |
|-------|------|----------|----------------|
| `schema_version` | string | yes | `"1"` |
| `uuid` | string | yes | UUID v4 — stable cross-reference key |
| `title` | string | yes | Short human-readable name |
| `status` | enum | yes | Canonical: `backlog`, `refined`, `in_progress`, `implementing`, `review`, `complete`, `abandoned`, `superseded`, `wont-do`. Legacy spellings that normalize to one of those: `open`, `new`, `blocked` → `backlog`; `ready` → `refined`; `in-progress` → `in_progress`; `done`, `resolved`, `closed`, `completed` → `complete`; `wontfix` → `abandoned`. Plus `deferred`, which parks an item (see [Parking an item](#parking-an-item)). Nothing validates this field on write, so it is a convention, not an enum: unrecognized values pass through to every reader unchanged. Authority is `cortex_command.common._STATUS_MAP` (which spelling means what) and `cortex_command.common.TERMINAL_STATUSES` (which count as finished) |
| `priority` | enum | yes | `critical`, `high`, `medium`, `low` |
| `type` | enum | yes | `feature`, `bug`, `chore`, `spike`, `idea`, `epic` |
| `tags` | array | no | Inline YAML only: `[tag1, tag2]` |
| `created` | date | yes | `YYYY-MM-DD` |
| `updated` | date | yes | `YYYY-MM-DD` — auto-updated by `cortex-update-item` |
| `lifecycle_slug` | string | no | Kebab-case slug linking to `cortex/lifecycle/{slug}/`; or `null` |
| `lifecycle_phase` | string | no | Current lifecycle phase (`research`, `specify`, `plan`, `implement`, `implement-rework`, `review`, `complete`, `escalated`); or `null` |
| `session_id` | string | no | ID of the overnight session currently working on this item; or `null` |
| `blocks` | array | no | Inline YAML only: `[1, 5]` (numeric IDs of items this item blocks) |
| `blocked-by` | array | no | Inline YAML only: `[3, 7]` (numeric IDs of items blocking this one) |
| `parent` | integer | no | Numeric ID of a parent epic item |
| `research` | string | no | Path to prior research artifact (e.g. `cortex/research/topic/research.md`); set by `/cortex-lifecycle:discovery` |
| `spec` | string | no | Path to spec artifact; set by `/cortex-lifecycle:refine` (e.g. `cortex/lifecycle/{slug}/spec.md`) |
| `discovery_source` | string | no | Path to the `/cortex-lifecycle:discovery` research artifact that produced this ticket; triggers auto-load of the prior research on `/cortex-lifecycle:refine` start |
| `repo` | string | no | Absolute path to target repository (e.g. `~/src/my-app`); `null` = current repo (default) |
| `complexity` | string | no | Lifecycle complexity tier (`simple`, `moderate`, `complex`) — `simple` work is implemented directly and never enters the lifecycle |
| `criticality` | string | no | Criticality tier (`low`, `medium`, `high`, `critical`) |
| `areas` | array | no | Inline YAML list of area tags (`[area1, area2]`); written by `/cortex-lifecycle:refine` |

**Inline array syntax is mandatory.** All array fields (`tags`, `blocks`, `blocked-by`) must use `[value1, value2]` form — never the multiline `- item` form.

### Parking an item

Two spellings park an item, and both are honoured: `status: deferred`, or a `deferred` entry in `tags`. A parked item is annotated in `index.md` and excluded from the `## Refined` / `## Backlog` ready sections and from triage.

Parked is **not** terminal. The item is genuinely unfinished, so it does not count toward closing a parent epic — an epic whose only remaining children are parked stays open.

### Minimal item template

```markdown
---
schema_version: "1"
uuid: <uuid4>
title: Short descriptive name
status: backlog
priority: medium
type: feature
tags: []
created: YYYY-MM-DD
updated: YYYY-MM-DD
lifecycle_slug: null
lifecycle_phase: null
session_id: null
blocks: []
blocked-by: []
areas: []
---

Optional markdown body describing the problem and acceptance criteria.
```

---

## `/cortex-backlog:backlog` Skill Workflow

The `/cortex-backlog:backlog` skill manages backlog items interactively. Invoke with a subcommand:

```
/cortex-backlog:backlog <subcommand>
```

When invoked without a subcommand, the skill presents the available actions.

### `add`

Creates a new backlog item from a title.

1. Scans `cortex/backlog/` and `cortex/backlog/archive/` for the highest existing numeric ID.
2. Assigns the next sequential ID (zero-padded to three digits).
3. Derives a slug from the title (lowercase, kebab-case).
4. Creates `cortex/backlog/NNN-slug.md` with populated frontmatter and defaults (`status: backlog`, `priority: medium`, `type: feature`).
5. Opens the file for review or editing.
6. Regenerates the backlog index.

### `list`

Reads `cortex/backlog/index.md` and presents the summary table. If the index is absent it is regenerated on demand (the index is a local cache, not version-controlled).

### `pick`

Interactive item selector. Filters to actionable items (status `backlog` or `in_progress`, not blocked), sorts by priority then ID, and presents a selection. After selection, offers to start a lifecycle, view details, or mark as in-progress.

### `ready`

Reads `cortex/backlog/index.md` and presents items from the Ready section (items with no unresolved `blocked-by` entries).

### `archive`

Updates item status in place using `cortex-update-item`:

```bash
cortex-update-item <item> --status complete
cortex-update-item <item> --status abandoned
```

No file is moved. The script cascades `blocked-by` cleanup across the backlog and auto-closes parent epics when all children reach a terminal status.

### `reindex`

Runs `generate-backlog-index` to regenerate `cortex/backlog/index.md` and `cortex/backlog/index.json`.

---

## Overnight Readiness Gates

Before an item is eligible for overnight execution, `filter_ready()` in `cortex_command/overnight/backlog.py` applies five checks in order. An item fails at the first gate it does not pass.

**Gate 1 — Status.** The item's `status` must be one of the eligible values: `backlog`, `ready`, `in_progress`, `implementing`, or `refined`. Items in any other status (including `complete`, `abandoned`, `review`) are excluded.

**Gate 2 — Blocked.** The item's `blocked-by` list must not contain any item that is itself in a non-terminal status. If any blocker is still active, the item is ineligible. Terminal statuses that satisfy this gate are (canonical source: `cortex_command/common.py`): `complete`, `abandoned`, `done`, `resolved`, `wontfix`, `wont-do`, `won't-do`.

**Gate 3 — Type (epics excluded).** Items with `type: epic` are non-implementable and always excluded. Epics are containers produced by `/cortex-lifecycle:discovery`; their children are the actionable items.

> **`type: epic` gates implementability, not grouping.** This gate is the one place `type: epic` is load-bearing. It does *not* decide who a ticket's children are: `cortex-build-epic-map` groups under any id another item names as its `parent`, whether or not that parent is typed `epic`. Restricting grouping to typed epics dropped the relationship silently — declared in frontmatter, absent from the envelope, no error — which on this repo hid 14 tickets across 7 parents, one of them (#357, typed `chore`) with eight children. A ticket that heads a group is still selectable work unless its own `type` says otherwise.

**Gate 4 — Research artifact.** The file `cortex/lifecycle/{slug}/research.md` must exist on disk, where `{slug}` is taken from `lifecycle_slug` (falling back to a slugified form of the title). The item's `research` frontmatter field is not consulted for this check.

**Gate 5 — Spec artifact.** The file `cortex/lifecycle/{slug}/spec.md` must exist on disk. A `plan.md` is not required at this stage — if missing, it is generated by the overnight session before implementation begins.

> **Note — gates check file existence, not content quality.** Gates 4 and 5 only verify that `research.md` and `spec.md` exist on disk. A spec file that exists but contains only a one-line problem statement will pass Gate 5 — the item will be queued — but the overnight session will be unable to produce a verifiable plan and may produce incorrect or incomplete work. See the thin spec example below.

**Thin spec example.** A spec like the following passes Gate 5 because the file exists, but causes the plan agent to defer or produce low-quality output — it has no Requirements section and no acceptance criteria for the plan agent to check against:

```markdown
# Specification: add-dark-mode

## Problem Statement

Users want a dark mode.
```

When the plan agent opens this spec, it has no verifiable criteria (no requirements, no acceptance criteria, no scope boundaries) to build a task list against. The overnight session may produce an over-broad plan, miss key constraints, or stall at review. To avoid this, ensure every spec includes at minimum a Requirements section with concrete acceptance criteria before the item enters the overnight queue.

Items that pass all five gates are scored and grouped into batches for overnight execution.

---

## Discovery Bootstrapping Lifecycle Artifacts

When `/cortex-lifecycle:discovery` decomposes research into backlog tickets, it writes a `discovery_source` frontmatter field on each created item pointing to the research artifact (e.g. `cortex/research/my-topic/research.md`).

When `/cortex-lifecycle:refine` starts on an item that has `discovery_source` set, it automatically loads the prior research, presents a summary, and asks whether to skip re-investigation (default: skip). In overnight contexts the skip is applied automatically. If the user declines, the research artifact is loaded as additional context and investigation proceeds normally.

This coupling means that features discovered via `/cortex-lifecycle:discovery` arrive at lifecycle with research already in hand, avoiding redundant investigation.

---

## `cortex-update-item` CLI Reference

`cortex-update-item` (registered as a console script in `pyproject.toml`; canonical source lives at `cortex_command/backlog/update_item.py`) is the canonical tool for automated write-backs to backlog frontmatter. It is used by the `/cortex-lifecycle:refine` skill, lifecycle hooks, and the overnight pipeline to update items without manual editing.

```
cortex-update-item <slug-or-uuid> [--flag value ...]
```

**Lookup.** The first argument is matched against item filenames (exact stem, then substring), then against `uuid` fields. UUID prefix matching is supported.

**Field updates.** Each `--flag value` argument sets a frontmatter field. The `updated` field is always set to today's date automatically. Use `--flag null` or `--flag none` to clear a field.

**Side effects on every update:**
- Writes the updated file atomically (write-then-rename).
- Appends `status_changed` or `phase_changed` events to the sidecar `{stem}.events.jsonl` log.
- Regenerates `cortex/backlog/index.json`, `cortex/backlog/index-full.json` and `cortex/backlog/index.md` via the `cortex-generate-backlog-index` console script (canonical source `cortex_command/backlog/generate_index.py`; users invoke the console script, not the file directly). These index files are a **regenerated local cache and are not version-controlled** (gitignored): they are rebuilt on every `cortex-update-item` and on demand by consumers that read them, so they never need to be committed.

**`index.json` vs `index-full.json`.** Same record shape, different corpus. `index.json` holds only active items and answers "what is still open" — it is what the ready list, triage's ready set, and overnight selection read. `index-full.json` holds every non-archived item, active and terminal, and exists because a group head is usually terminal by the time anyone asks about it: reading the active-only index made most of them invisible to `cortex-build-epic-map`. Anything grouping or counting epics should read `index-full.json`; anything deciding what to work on next must not.

**Additional side effects for terminal status transitions** (`complete`, `abandoned`, `done`, `resolved`, `wontfix`, `wont-do`, `won't-do` — full list in `cortex_command/common.py`):
- Removes the closed item's ID and UUID from `blocked-by` arrays across all active backlog items.
- Auto-closes the parent epic if all sibling items have reached a terminal status.

**Exit codes:** 0 on success; 1 if the item is not found or no fields are provided.

### Examples

```bash
# Mark an item complete by slug
cortex-update-item 030-cf-tunnel-fallback-polish --status complete

# Update lifecycle phase by UUID
cortex-update-item 550e8400-... --lifecycle-phase implement

# Clear the session_id field
cortex-update-item 030-cf-tunnel-fallback-polish --session-id null

# Update multiple fields at once
cortex-update-item 030-cf-tunnel-fallback-polish --status complete --session-id null
```

---

## Keeping This Document Current

This document describes the backlog system as implemented at the time of writing. When any of the following change, update this document:

- `cortex_command/common.py` — changes to `TERMINAL_STATUSES` or `_STATUS_MAP`, the two declarations of the status vocabulary
- `cortex_command/overnight/backlog.py` — changes to `ELIGIBLE_STATUSES` or `filter_ready()` gate logic
- `skills/backlog/references/schema.md` — additions or removals from the frontmatter schema
- `skills/backlog/SKILL.md` — new subcommands or changed subcommand behavior
- `cortex_command/backlog/update_item.py` (invoked as `cortex-update-item`) — changes to the CLI interface or side-effect behavior
- `skills/discovery/SKILL.md` — changes to how `discovery_source` is written or consumed
