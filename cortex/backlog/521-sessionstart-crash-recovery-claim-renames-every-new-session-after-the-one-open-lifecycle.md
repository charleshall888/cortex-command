---
schema_version: "1"
uuid: 8d919794-2748-421e-a07d-85b0ebeb3247
title: SessionStart crash-recovery claim renames every new session after the one open lifecycle
status: complete
priority: medium
type: bug
created: 2026-12-10
updated: 2026-12-10
tags: ['hooks scan-lifecycle']
blocked-by: []
blocks: []
---
Filed from wild-light, 2026-12-10.

## What happens

In wild-light, every new Claude Code session gets the title `one-bolt-landing-every-bolt-weather`. That includes sessions that have nothing to do with that lifecycle (for example a one-question check on an MCP server).

## Why

`cortex_command/hooks/scan_lifecycle.py`, `main()`:

1. If no `.session` file matches the new session id and there is exactly one incomplete lifecycle, the hook calls `claim_single_feature()`. It treats the new session as a crash recovery and writes the new session id into that feature's `.session`.
2. It then sets `hookSpecificOutput.sessionTitle = active_feature` (feature #8, backlog 008).

So while a repo has exactly one incomplete lifecycle, every fresh `startup` session is claimed and renamed. The claim also moves `.session` to the newest session, so the session that really owns the lifecycle loses it. With 2+ incomplete lifecycles this does not happen (the multi-incomplete prompt path runs instead).

## Fix

- Do not claim on `source == "startup"` with no evidence. Claim only on `resume` (or when the session id already matches). A fresh session gets the lifecycle as context, not as ownership.
- Set `sessionTitle` only when the session id matched a `.session` file, never from the single-incomplete fallback.
- Test: one incomplete lifecycle owned by session A; a new `startup` session B gets no `sessionTitle` and `.session` still holds A.

## Workaround

None that is clean. Closing the one open lifecycle stops it until the next lifecycle is opened alone.
