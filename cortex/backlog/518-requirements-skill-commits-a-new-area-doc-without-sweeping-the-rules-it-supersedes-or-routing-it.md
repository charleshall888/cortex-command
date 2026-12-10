---
schema_version: "1"
uuid: de4750d6-1bb1-4c2a-8e5b-723081ea9342
title: Requirements skill commits a new area doc without sweeping the rules it supersedes or routing it
status: complete
priority: medium
type: feature
created: 2026-10-28
updated: 2026-12-10
tags: ['requirements']
blocked-by: []
blocks: []
---

Moved from wild-light #773. Found in wild-light, 2026-10-07, after `/cortex-core:requirements skill-cards` and `soul-squads`.

## Why

§ 3 "Accept and commit" validates and commits the target doc only. A new area doc usually supersedes rules in other docs, and the skill neither sweeps for them nor routes the new doc. Observed in one session:

- **Stale rules survived the commit.** After `skill-cards.md` replaced a skill-tree system, `melee-combat.md` still said the power attack was "skill-gated" (plus an open question built on it), and `combat.md` still said souls fund levels "per characters-classes.md". A later review found both, one commit late.
- **The new doc was unreachable until routed by hand.** No `## Conditional Loading` line existed for `skill-cards` or `soul-squads`, so no lifecycle `areas:` key would load them.
- **Detail landed in the always-loaded doc.** Revival rules decided mid-interview were written into `project.md`, which every consumer loads, then moved to the routed area doc (`combat.md`), saving about 870 bytes on every load.

**Expected net effect**: fewer stale-rule fixes after the fact; no growth in the skill beyond a few lines.

## What to change

Add to `skills/requirements/SKILL.md` § 3, before the commit:

- Grep the other requirements docs for the terms the new doc replaces, and edit each contradicted rule in place (or list it for approval).
- For a new area doc, add its `## Conditional Loading` line in `project.md`.
- A rule belongs in the area doc that its routing keys reach. `project.md` keeps at most a one-line summary and a link.

## Edges

- The sweep proposes edits; the user approves them with the doc, as today.
- Repo-local registration (size budgets, index config) stays the repo's concern; only the cortex-owned route line is the skill's job.

## Touch points

`skills/requirements/SKILL.md` § 2 Synthesize and § 3; `plugins/cortex-core/` mirror.
