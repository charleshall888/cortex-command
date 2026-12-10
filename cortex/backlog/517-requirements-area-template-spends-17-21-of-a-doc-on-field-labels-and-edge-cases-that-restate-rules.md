---
schema_version: "1"
uuid: e7e31cde-43f4-45fe-ba81-02b7897be04c
title: Requirements area template spends 17-21% of a doc on field labels and edge cases that restate rules
status: complete
priority: medium
type: feature
created: 2026-10-28
updated: 2026-12-10
tags: ['requirements', 'token-cost']
blocked-by: []
blocks: []
---

Moved from wild-light #772. Found in wild-light, 2026-10-07, after writing two area docs (`skill-cards.md`, `soul-squads.md`) with `/cortex-core:requirements`.

## Why

The Area template asks for one H3 per capability with five labelled fields: `**Description**`, `**Inputs**`, `**Outputs**`, `**Acceptance criteria**`, `**Priority**`. The labels and short Inputs/Outputs lines rarely say anything the Description does not ("Inputs: None.", "Outputs: The card in the hand.", "Priority: must" ten times over). Measured on the two new wild-light docs, those label lines are **21%** of `skill-cards.md` (1,649 of 8,015 bytes) and **17%** of `soul-squads.md` (1,061 of 6,401 bytes). Agents re-read these docs at every lifecycle phase.

A second leak: `## Edge Cases` invites restating rules the functional requirements already give ("full hand opens the swap", "captain dead → acting captain"). A review pass cut 6 such lines across the two docs with no rule lost.

**Expected net effect**: roughly 15–20% fewer bytes per new area doc, no rule lost.

## What to change

In `skills/requirements/SKILL.md` § Synthesize, Area:

- A capability is an H3 with its rules as bullets. Write Inputs/Outputs only when they are not obvious from the rules.
- State a doc-level default priority once under `## Overview`; write `**Priority**` on an H3 only when it differs.
- `## Edge Cases` holds only conditions no functional requirement covers. Never restate one.

## Edges

- `cortex-validate-requirements-doc` checks only H2s, so nothing there depends on the H3 field labels. Check that `build_requirements_index`-style consumers in other repos do not read them before dropping them.
- Existing docs need no rewrite; the compact mode (#509) can apply it.

## Touch points

`skills/requirements/SKILL.md` (Area template); `plugins/cortex-core/` mirror.
