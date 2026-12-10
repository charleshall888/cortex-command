---
schema_version: "1"
uuid: 047d16bf-e443-487a-8e0d-ed6ae2fdf346
title: SessionStart scanner lists cancelled lifecycles as incomplete forever
status: complete
priority: low
type: bug
created: 2026-09-21
updated: 2026-12-10
tags: ['hooks scan-lifecycle']
blocked-by: []
blocks: []
---
Filed from wild-light, 2026-09-21, during a docs and codebase audit.

`cortex_command/hooks/scan_lifecycle.py` drops a feature from the incomplete list only when its encoded phase is `complete` (around line 1084). A feature whose phase is `cancelled` falls through and is listed at every SessionStart as "Multiple incomplete lifecycles — select one to resume: <x> (cancelled)". `common.py` already treats `cancelled` as terminal (`_EVENTS_TERMINAL_STATES`), and #470 exempted cancelled only from the mismatch detector, not from this enumeration.

Seen in wild-light with three cancelled lifecycles. Workaround used there: `git mv` them into `cortex/lifecycle/archive/`.

Fix: exclude `cancelled` (and `escalated`/wontfix if the same) from the incomplete enumeration, with a test.
