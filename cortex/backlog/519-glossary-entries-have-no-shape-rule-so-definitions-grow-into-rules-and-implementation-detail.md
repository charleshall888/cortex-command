---
schema_version: "1"
uuid: 919cc0b8-dfb8-48aa-a160-1cd3409c0d80
title: Glossary entries have no shape rule, so definitions grow into rules and implementation detail
status: complete
priority: medium
type: feature
created: 2026-10-28
updated: 2026-12-10
tags: ['requirements', 'glossary', 'token-cost']
blocked-by: []
blocks: []
---

Moved from wild-light #774. Found in wild-light, 2026-10-07. Builds on #223 (project glossary).

## Why

`cortex-append-glossary-term` accepts any definition, and the requirements skill gives no shape for one. wild-light's `glossary.md` grew to 10,463 bytes and hit its byte ceiling mid-interview, blocking a commit. Most of the bulk was rules, numbers, history and implementation detail inside definitions, plus a free-form `## Terms` H3 section the tool never reads. Rewriting it to one or two sentences per term cut it to 4,213 bytes (**−60%**) with every term that a doc uses kept. Five entries were used by no doc at all.

Matt Pocock's `domain-modeling` skill (github.com/mattpocock/skills, `GLOSSARY-FORMAT.md`) uses the same `## Language` bold-term shape cortex already has, with three rules that would have prevented this: "One or two sentences max. Define what it IS, not what it does"; the glossary is "totally devoid of implementation details"; and an `_Avoid_:` line naming synonyms not to use. His docs also note that these files grow without limit once an agent can write to them.

**Expected net effect**: glossary stays a fraction of its current size; critical-review, which receives `## Language` word for word, gets a smaller and sharper block.

## What to change

- `skills/requirements/SKILL.md` § Glossary: a definition is one or two sentences saying what the term is. No rules, numbers or implementation; those live in the area doc. End with `Avoid: …` when synonyms are in play.
- `cortex-append-glossary-term`: warn (state `too-long`) when a definition exceeds a length dial, and accept `--avoid` to append the Avoid list.
- Optionally let the skill write `## Flagged ambiguities` entries; today no producer writes that section.

## Edges

- Keep `## Language` as the only section critical-review reads.
- A warning, not a refusal: the user can still confirm a long definition.

## Touch points

`skills/requirements/SKILL.md`; `cortex_command/lifecycle/append_glossary_term_cli.py` and its tests; `plugins/cortex-core/` mirror.
