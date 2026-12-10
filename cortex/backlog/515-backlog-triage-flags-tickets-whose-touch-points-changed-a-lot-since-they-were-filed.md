---
schema_version: "1"
uuid: a4cdeb2a-8eb4-417f-8768-d78eae469ff3
title: Backlog triage flags tickets whose touch-points changed a lot since they were filed
status: backlog
priority: medium
type: feature
created: 2026-10-27
updated: 2026-10-27
tags: ['triage', 'backlog']
blocked-by: []
blocks: []
---
## Why
A staleness audit of the wild-light backlog on 2026-10-27 found 5 of about 25 ready tickets already fixed or obsolete (748, 750, 761, 769, 770), and 779 done in substance while still `backlog`. Each one cost an agent a read of code and history to find out. `cortex-backlog-triage` lists them as ready with no hint.

## Shape
At index build, for each open ticket, count commits since its `created`/`updated` date on the paths it names (touch-points, backticked repo paths) and flag paths that no longer exist. Print a short `maybe stale` marker on the triage row (e.g. `3 named paths gone, 40 commits since filed`). Cheap: `git log --since` per path, cached by HEAD.

Optional: a commit trailer or `(NNN)` subject tag that a post-merge hook reads to suggest closing the ticket.

## Edges
A ticket that names no paths gets no marker. A deleted path is the strongest signal (770 named only files the v1 generator deletion removed).

## Touch-points
`cortex-backlog-triage`, the index generator.
