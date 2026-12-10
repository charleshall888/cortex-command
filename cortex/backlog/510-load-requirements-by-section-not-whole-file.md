---
schema_version: "1"
uuid: bd0846ba-0a1f-464c-a0dd-c3b58958e860
title: Load requirements by section, not whole file
status: backlog
priority: low
type: feature
created: 2026-09-21
updated: 2026-09-21
tags: ['requirements', 'token-cost', 'filed-from-wild-light']
blocked-by: []
blocks: []
---
Filed from wild-light, 2026-09-21, during a trim of its agent docs.

## Why

`cortex-load-requirements` selects whole files by area key. A feature touching one system reads every section of every matched doc. Trimming shrinks the files but does not fix the granularity: a gameplay feature still reads all of `engineering.md` (twelve H2 sections, from EventBus to save/serialization).

wild-light already has a finer map. `scripts/tools/build_requirements_index.py` + `cortex/requirements/_index.config.json` map each **section** to the code globs it governs and generate `cortex/requirements/INDEX.{md,json}` (72 triggers across 21 docs). No cortex verb reads it.

## What to change

- Let `cortex-load-requirements` emit `path#section` entries, not only paths. Two possible sources: a section-level applies-to map (like wild-light's INDEX.json) matched against the feature's changed or planned files, or area keys declared per section.
- Keep whole-file loading as the fallback when no section map exists.
- Report how many bytes the selection saved against whole-file loading, so the gain is measured.

## Edges

- Review's drift check must still see the sections it judges.
- Section anchors become load-bearing identifiers. The validator should fail on a renamed or removed anchor that a map still names (wild-light's generator already warns on a config/doc section mismatch).

## Touch points

`cortex_command/lifecycle/load_requirements_cli.py`; the consumers in `skills/refine/references/clarify.md`, `skills/research/SKILL.md`, `skills/build/references/review.md`; possibly upstreaming `build_requirements_index.py`.
