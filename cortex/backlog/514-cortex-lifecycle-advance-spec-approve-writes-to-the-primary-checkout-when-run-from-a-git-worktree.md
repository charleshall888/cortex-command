---
schema_version: "1"
uuid: b62631a7-0848-40bd-b7e2-1f95521293f9
title: cortex-lifecycle-advance spec-approve writes to the primary checkout when run from a git worktree
status: backlog
priority: medium
type: bug
created: 2026-09-21
updated: 2026-09-21
tags: ['cli', 'lifecycle', 'worktree']
blocked-by: []
blocks: []
---
## Why

Run from a git worktree under `<repo>/.claude/worktrees/<name>/` (wild-light, 2026-09-21, feature `band-the-point-light-on-every`, backlog #651), `cortex-lifecycle-advance spec-approve` resolved the repo root to the **primary checkout** (`/Users/charliehall/Workspaces/wild-light`) and wrote there:

- created `cortex/lifecycle/band-the-point-light-on-every/events.log` in the primary with the single `spec_approved` row (the lifecycle dir only existed in the worktree),
- edited the primary's copy of the backlog ticket (`status: refined`, `spec:`, `updated:`),
- and left both **staged** in the primary's index.

Its stdout still reported `{"state":"approved", ... "emitted":["spec_approved"]}` with no hint of the path.

Every other verb in the same session resolved to the worktree: `cortex-refine start`, `cortex-refine reconcile-clarify`, `cortex-update-item`, `cortex-lifecycle-stage-artifacts` (which committed the worktree's artifacts). `cortex-lifecycle-state --feature` read `{}` from the primary and the right tier/criticality from the worktree, so state reads are worktree-correct while this one write is not.

## Likely cause

`spec-approve` (or the write-back helper it calls) finds the repo root by something other than the cwd's `git rev-parse --show-toplevel` — e.g. walking to the first `.git` *directory* (a worktree has a `.git` *file*), or reading `git rev-parse --git-common-dir`.

## Acceptance

- From a worktree, `spec-approve` writes the event row, `status: refined`, `spec:` and `areas` into the **worktree's** `cortex/`, and never touches the primary.
- The verb's JSON reports the absolute path of every file it wrote.
- A test creates a worktree with `git worktree add`, runs the verb there, and asserts the primary tree is unchanged.

## Recovery used on 2026-09-21

Reverted the primary's staged ticket and removed the stray lifecycle dir; appended the `spec_approved` row to the worktree's events.log; `cortex-update-item --status refined --spec ...` in the worktree; committed as `3774c2fde` on `claude/cortex-core-refinement-planning-f21705`.
