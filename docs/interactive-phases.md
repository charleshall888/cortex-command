[← Back to Agentic Layer](agentic-layer.md)

# Interactive Phases Guide

**For:** Users running their first `/cortex-lifecycle:build` or `/cortex-lifecycle:refine` — or anyone wanting to understand how interactive phases work.  **Assumes:** Basic familiarity with Claude Code skills.

When you invoke `/cortex-lifecycle:build`, `/cortex-lifecycle:refine`, `/cortex-lifecycle:discovery`, or `/interview`, the agent pauses to ask questions and produce artifacts. This guide explains what each interactive phase produces, what questions to expect, and how the artifacts flow between skills. Read this before your first `/cortex-lifecycle:refine` or `/cortex-lifecycle:build` run to avoid surprises.

---

## Artifact Flow Overview

The skills form a pipeline. Each skill produces artifacts that the next skill consumes:

```
/cortex-lifecycle:discovery
    |
    v
backlog tickets (cortex/backlog/NNN-slug.md)
    |
    v  (/cortex-lifecycle:refine or /cortex-lifecycle:build picks up discovery artifacts automatically)
/cortex-lifecycle:refine  (Clarify → Research → Spec)
         -->  cortex/lifecycle/{slug}/research.md
         -->  cortex/lifecycle/{slug}/spec.md
    |
    v
/cortex-lifecycle:build (plan phase)
    |
    v
cortex/lifecycle/{slug}/plan.md
    |
    v
Implement (commits to git)
    |
    v
cortex/lifecycle/{slug}/review.md  (complex tier / high / critical criticality only)
```

You do not need to run all three skills — `/cortex-lifecycle:build` on a fresh feature covers the full journey. The other skills exist for partial workflows: `/cortex-lifecycle:discovery` when you have a vague idea, and `/cortex-lifecycle:refine` when you want to prepare a backlog item before overnight execution.

---

## /cortex-lifecycle:build — Full Feature Lifecycle

`/cortex-lifecycle:build <feature>` drives a feature from idea to merged code. The early phases (Clarify, Research, Specify) are delegated to `/cortex-lifecycle:refine` internally; the later phases (Plan, Implement, Review, Complete) run directly in the lifecycle context.

### Phase Sequence

| Phase | What happens | Artifact produced | Interactive? |
|-------|-------------|-------------------|-------------|
| Clarify | Agent asks intent, complexity, and criticality | none (output captured internally) | Yes — up to 5 questions |
| Research | Agent reads codebase, dependencies, and requirements | `cortex/lifecycle/{feature}/research.md` | Minimal — a tier re-assessment note only |
| Specify | Structured requirements interview covering problem statement, requirements, non-requirements, edge cases, technical constraints | `cortex/lifecycle/{feature}/spec.md` | Yes — spec approval required |
| Plan | Agent produces a task breakdown; orchestrator reviews before approval | `cortex/lifecycle/{feature}/plan.md` | Yes — plan approval (merged with the branch/dispatch choice) |
| Implement | Agent executes tasks as commits | Source code + commits | Optional — user can monitor or leave it running |
| Review | Multi-agent verdict (complex tier or forced by criticality) | `cortex/lifecycle/{feature}/review.md` | No — automated; results presented for acceptance |
| Complete | events.log closure, backlog item closed | events.log update | No |

### What to Expect in Each Phase

**Clarify** — The agent asks focused questions: What problem does this solve? Who benefits? Any specific requirements? What is the scope? Expect at most 5 questions. Answer these directly; this is not the deep requirements interview — that happens in Specify.

**Research** — Mostly automated. The agent reads relevant files, then re-assesses the tier with the research in hand and tells you if its assessment changed. The tier can also be changed manually at any time, in either direction.

**Specify** — The agent conducts a structured requirements interview covering:
- Problem statement (one paragraph)
- Requirements with acceptance criteria
- Non-requirements (explicit exclusions)
- Edge cases and expected behavior
- Technical constraints from research

The agent presents a draft spec and asks for approval. Review it carefully — once approved, the spec drives planning. Request changes if anything is wrong or missing; the agent will revise and re-present.

**Plan** — Automated task breakdown followed by an orchestrator review. The plan is presented for your approval before implementation begins — this is your last chance to adjust scope before code is written. The approval surface is **merged with the implementation branch/dispatch choice**: on `main`, the options are the branch modes (current branch / worktree / feature branch) plus "Approve plan but wait to implement". Selecting any branch mode approves the plan and proceeds; "wait" approves but pauses (resume later via re-invocation). Request changes or cancel via the "Other" free-text option.

**Implement** — The agent works through the plan tasks. Each task produces one or more commits. You can monitor progress or leave the session running. If the feature is complex or high-criticality, a review phase follows.

**Review** — For complex tier features or high/critical criticality, a multi-agent review runs automatically after implementation. The verdict (APPROVE, CHANGES_REQUESTED, or REJECTED) is presented. CHANGES_REQUESTED sends the feature back to implement for rework.

### Resuming a Lifecycle

`/cortex-lifecycle:build <feature>` can be run at any time. The skill detects the current phase by checking which artifacts exist in `cortex/lifecycle/{feature}/`:

- No directory → starts at Clarify
- `research.md` exists, no `spec.md` → resumes at Specify
- `spec.md` exists, no `plan.md` → starts at Plan
- `plan.md` exists with unchecked tasks → resumes at Implement
- All tasks checked, no `review.md` → starts Review (if applicable) or Complete

### Complexity and Criticality

Two parameters govern the lifecycle:

- **Complexity tier** (`simple` | `moderate` | `complex`) — set during Clarify, governs research breadth and which phases run. `simple` means there is nothing to decide, and it gets **no lifecycle at all**: the agent implements it in the conversation and closes the ticket, and `/cortex-lifecycle:refine` stops rather than speccing it. `moderate` takes the short road, skipping Plan and Review. `complex` takes the full road and may use the critical-review skill on the spec.
- **Criticality** (`low` | `medium` | `high` | `critical`) — set during Clarify, sets research breadth and reviewer count, and forces Review for high/critical regardless of tier. It does **not** affect model selection; cortex selects no models (→ [ADR-0032](../cortex/adr/0032-cortex-selects-no-model.md)).

Both can be overridden at any point by asking the agent to change them.

**Persistence note**: When the complexity tier changes mid-lifecycle, the agent records it as a `complexity_override` event in `cortex/lifecycle/{feature}/events.log` — in either direction, since the override supersedes the otherwise up-only reconcile. It is NOT written back to the backlog item's YAML frontmatter — the `complexity:` field in the backlog item is set only during the Clarify phase and does not change thereafter. The active tier for all subsequent phases is determined by reading `events.log` at resume time.

---

## /cortex-lifecycle:refine — Clarify → Research → Spec in One Invocation

`/cortex-lifecycle:refine <item>` prepares a single backlog item for overnight autonomous execution. It runs exactly the same Clarify, Research, and Specify phases as `/cortex-lifecycle:build`, but stops before planning. When `/cortex-lifecycle:refine` completes, the backlog item has `status: refined` and a linked spec — the overnight runner can plan and execute it without further human input.

### When to Use /cortex-lifecycle:refine

Use `/cortex-lifecycle:refine` when:
- You want to prepare a backlog item for the overnight runner
- You want to review and approve the spec before the agent plans autonomously
- You want to run Clarify and Research interactively on your schedule (morning) and defer planning to overnight

### Phase Sequence

| Phase | What happens | Artifact produced | Interactive? |
|-------|-------------|-------------------|-------------|
| Clarify | Same as lifecycle Clarify | Complexity + criticality written to backlog item | Yes — up to 5 questions |
| Research | Same as lifecycle Research | `cortex/lifecycle/{slug}/research.md` | Minimal |
| Spec | Same as lifecycle Specify | `cortex/lifecycle/{slug}/spec.md` | Yes — spec approval required |

After spec approval, `/cortex-lifecycle:refine` writes `status: refined` and `spec:` to the backlog item's YAML frontmatter. The next `/overnight` or `/cortex-lifecycle:build` run picks up these artifacts automatically and skips to planning.

### State Resumption

`/cortex-lifecycle:refine` resumes at the appropriate point:
- If both `research.md` and `spec.md` exist, refine is complete and exits at Step 6. To re-run, the user must explicitly say so (e.g., "rerun refine"); re-running resets `status` to `in_progress` until the new spec is approved.
- If `research.md` exists but not `spec.md`: resumes at Spec (applies a sufficiency check to verify the existing research covers the clarified intent)
- Otherwise: starts at Clarify

### Stale Artifact Limitation

The readiness gate (and `/cortex-lifecycle:build`'s phase detection) checks for artifact file existence only — it does not assess content freshness. A `spec.md` written months ago passes the gate and is scheduled for overnight execution exactly like a freshly approved spec. There is no automatic staleness detection.

**Workaround**: If you suspect `research.md` or `spec.md` is out of date (e.g., the codebase has changed significantly since the artifact was written), delete or rename the stale file and re-run `/cortex-lifecycle:refine` to regenerate it. Once the new artifact is approved, the feature is ready for overnight execution again.

---

## /cortex-lifecycle:discovery — Research → Backlog Tickets → Epic Grouping

`/cortex-lifecycle:discovery <topic>` is for topics that are not yet concrete enough for `/cortex-lifecycle:build`. It researches the problem space broadly, then decomposes findings into backlog tickets grouped by epic. Unlike `/cortex-lifecycle:build`, discovery does not produce a plan or write code.

### Phase Sequence

| Phase | What happens | Artifact produced | Interactive? |
|-------|-------------|-------------------|-------------|
| Clarify | Agent asks about scope and research focus | none (conversation output) | Yes — scoping questions |
| Research | Deep codebase and requirements exploration | `cortex/research/{topic}/research.md` | Minimal |
| Decompose | Findings broken into epics and backlog tickets | `cortex/backlog/NNN-slug.md` files per ticket | Yes — epic grouping review |

### What to Expect

**Clarify** — The agent asks what you want to understand, what's in scope, and how deep to go. `/cortex-lifecycle:discovery` requires a topic argument; for "what should I work on" / "next task" routing without a specific topic, use `/cortex-lifecycle:dev` instead.

**Research** — Automated. The agent reads codebase, requirements, and (if needed) external documentation. The resulting `cortex/research/{topic}/research.md` is a durable artifact — it is referenced by the backlog tickets created in Decompose.

**Decompose** — The agent groups findings into epics and creates one backlog ticket per concrete work item. Each ticket gets YAML frontmatter including a `discovery_source:` field pointing to the research artifact. The agent may ask for confirmation on epic groupings before writing tickets.

### Connecting Discovery to Lifecycle

When `/cortex-lifecycle:build` starts on a ticket created by `/cortex-lifecycle:discovery`:

1. It detects the `discovery_source:` field in the backlog item frontmatter.
2. It copies the referenced research into `cortex/lifecycle/{feature}/research.md`.
3. If a `spec:` field also exists, it copies that too and skips directly to Plan.
4. It announces what was bootstrapped and which phases were skipped.

This means a well-run `/cortex-lifecycle:discovery` session can eliminate hours of repeated research for every downstream feature.

---

## Artifact Flow Diagram

```
/cortex-lifecycle:discovery <topic>
    |
    +-- cortex/research/{topic}/research.md   (durable research artifact)
    +-- cortex/backlog/NNN-slug.md            (one per ticket, discovery_source: field set)
         |
         v  (when /cortex-lifecycle:build or /cortex-lifecycle:refine picks up the backlog item)
/cortex-lifecycle:refine <item>  -- OR --  /cortex-lifecycle:build <feature>  [early phases]
    |
    +-- cortex/lifecycle/{slug}/research.md   (implementation-level research)
    +-- cortex/lifecycle/{slug}/spec.md       (approved requirements spec)
         |
         v  (/cortex-lifecycle:build plan phase, or overnight runner)
/cortex-lifecycle:build <feature>  [plan phase]
    |
    +-- cortex/lifecycle/{slug}/plan.md       (task breakdown, orchestrator-reviewed)
         |
         v  (/cortex-lifecycle:build implement phase)
Implement
    |
    +-- Source code changes
    +-- Git commits (one per task)
         |
         v  (complex tier or high/critical criticality)
Review
    |
    +-- cortex/lifecycle/{slug}/review.md     (multi-agent verdict)
         |
         v
Complete
    |
    +-- events.log closure
    +-- Backlog item closed
    +-- PR created
```

---

## Keeping This Document Current

This document describes the interactive phases as implemented in the skill files under `skills/`. The canonical source of truth for each skill's behavior is its `SKILL.md`:

- `/cortex-lifecycle:build`: `skills/build/SKILL.md` and `skills/build/references/`
- `/cortex-lifecycle:refine`: `skills/refine/SKILL.md`
- `/cortex-lifecycle:discovery`: `skills/discovery/SKILL.md`

When a skill's phase sequence or artifact output changes, update this guide to match. The artifact flow diagram is the most likely section to drift — verify it against the skill files whenever a skill is substantially revised.
