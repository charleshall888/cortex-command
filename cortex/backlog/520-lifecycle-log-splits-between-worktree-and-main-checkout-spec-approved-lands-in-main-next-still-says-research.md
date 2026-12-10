---
schema_version: "1"
uuid: 24502691-16c8-4569-bdea-2044330668be
title: 'Lifecycle log splits between worktree and main checkout: spec_approved lands in main, next still says research'
status: backlog
priority: medium
type: bug
created: 2026-12-07
updated: 2026-12-07
areas: ['lifecycle']
blocked-by: []
blocks: []
---
Seen 2026-12-07 in wild-light worktree cortex-core-dev-e2b5ef, lifecycle one-bolt-landing-every-bolt-weather.

What happened: refine's spec-approve wrote spec_approved to the main checkout's cortex/lifecycle/<slug>/events.log. The other refine events went to the worktree's events.log. After that, cortex-lifecycle-next in the worktree still served state research, so build would not start.

Expected: every event for one lifecycle goes to one log (the roots.log path), so next sees spec_approved.

Workaround used: built straight from spec.md without the build skill.
