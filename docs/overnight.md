[← Back to Agentic Layer](agentic-layer.md)

# Overnight: In Depth

**For:** Users with features ready to run in autonomous overnight sessions.  **Assumes:** Familiarity with `/cortex-lifecycle:refine` and `/cortex-lifecycle:build`, and at least one backlog item with `status: refined`.

The overnight system runs fully autonomous development sessions while you sleep. You
select features from the backlog, approve a session plan, launch the runner as a
detached Python process, and go to bed. In the morning, `/cortex-overnight:morning-review` walks the
results, closes completed features, and surfaces any decisions that needed a human.

This document covers how it all works — the planning step you do before bed, the
execution machinery running while you sleep, and the morning close-out.

For mechanics, state files, recovery, and debugging procedures, see [overnight-operations.md](overnight-operations.md).

> **Jump to:** [Quick-Start](#quick-start-checklist) | [Per-repo Overnight](#per-repo-overnight) | [Prerequisites](#prerequisites--what-makes-a-feature-overnight-ready) | [Planning](#the-planning-phase) | [Deferral System](#the-deferral-system) | [Morning Review](#the-morning-review) | [Commands](#command-reference) | [Best Practices](#best-practices) | [Overnight vs interactive](#overnight-vs-interactive-refine--build)

---

## Quick-Start Checklist

### Evening (before you launch)

- [ ] Features in backlog have `status: refined`
- [ ] Each feature has `research:` and `spec:` frontmatter fields pointing to existing files
- [ ] `cortex/lifecycle/{slug}/spec.md` exists for each feature (run `/cortex-lifecycle:refine <item>` to produce it)
- [ ] The cortex CLI is installed with the overnight stack (`cortex-command[all]`; see [setup](setup.md)). Contributors working from a clone run `just python-setup` instead.
- [ ] Run `/cortex-overnight:overnight` in Claude Code — review and approve the session plan
- [ ] (Optional) Launch the [dashboard](dashboard.md) in a separate terminal: `cortex dashboard`
- [ ] Run `cortex overnight start` in a terminal

### Morning (after the session)

- [ ] Run `/cortex-overnight:morning-review` in Claude Code
- [ ] Answer any deferred questions from `deferred/`
- [ ] Review and merge the session PR (from `overnight/{session_id}` to main)
- [ ] Carry over any failed or deferred features to next session

---

## Per-repo Overnight

The overnight runner can be launched from any repo — not just cortex-command.

### Setup: cortex/lifecycle.config.md

Before running overnight in a new repo, create a `cortex/lifecycle.config.md` at the repo root — run `cortex init` to scaffold it, or copy the template from the cortex-lifecycle plugin asset `skills/build/assets/lifecycle.config.md`. That asset's frontmatter is the canonical, annotated scaffolded field list (including the `backlog:` backend block), kept byte-identical to the `cortex init` template by a parity test run under `just test` — see ADR-0017 — so it is the one place to copy from rather than an inline example that can drift.

The most important field is **`test-command`**. This is the shell command that runs after each feature branch merges to the integration branch during overnight execution. If tests fail, the runner attempts automated repair via a repair agent. If repair fails, the feature is paused and surfaced in the morning report.

**If you don't set `test-command`**: features merge with no validation. The overnight runner assumes success and moves on. This is the most common source of broken integration branches that aren't caught until morning.

Other fields:
- **`type`**: Informs model selection heuristics and review criteria
- **`demo-command`** / **`demo-commands`**: Optional. When `demo-command:` is set to a single string, the morning-review walkthrough (Section 2a) offers to spin up a demo worktree from the overnight integration branch and print that launch command. The agent prints the command for you to run manually — it never executes it. Only offered when the session is local (no `$SSH_CONNECTION`) and the overnight branch exists. Examples: `godot res://main.tscn`, `uv run fastapi run src/main.py`, `npm start`. Alternatively, `demo-commands:` may be configured as a list of `label:` / `command:` entries; the morning-review agent reasons from the completed-feature context (Section 2 "Key files changed") to select the most relevant entry and offer it. If none is relevant to the completed feature, the section is skipped silently.
- **`commit-artifacts`**: Whether lifecycle artifacts (spec, plan, review) are committed to the repo

### Launching from another repo

**From the cortex-command repo:** run `cortex overnight start`.

**From any other repo:**

1. Ensure `cortex/lifecycle.config.md` exists at the repo root with `test-command` configured.
2. Open a Claude session in that repo's directory.
3. Run `/cortex-overnight:overnight` — it will generate the session plan and write the state file to `cortex/lifecycle/sessions/{session_id}/overnight-state.json` inside that repo.
4. In a terminal, launch the runner with the explicit state file path:
   ```bash
   cortex overnight start --state cortex/lifecycle/sessions/{session_id}/overnight-state.json
   ```

**Status and log:**

```bash
cortex overnight status               # current session status
cortex overnight logs                 # tail event log
cortex-jcc overnight-smoke-test       # pre-launch sanity check (Just recipe via plugin wrapper)
```

---

## Prerequisites — What Makes a Feature Overnight-Ready

Overnight does **not** run interactive research or spec phases. Features must be fully
prepared before selection. The readiness gate checks four things:

| Requirement | Where it comes from |
|-------------|-------------------|
| `status: refined` in backlog frontmatter | Set by `/cortex-lifecycle:refine` on spec approval, or manually with `/cortex-backlog:backlog` |
| `research:` field in backlog YAML pointing to an existing file | Produced by `/cortex-lifecycle:refine` or `/cortex-lifecycle:discovery` |
| `spec:` field in backlog YAML pointing to an existing file | Produced by `/cortex-lifecycle:refine` or `/cortex-lifecycle:discovery` |
| `cortex/lifecycle/{slug}/spec.md` exists on disk | Produced by `/cortex-lifecycle:refine <item>` |

A feature that passes all four checks is eligible for overnight selection. Features
that fail the gate are reported as ineligible with a reason — they don't silently drop.

**The typical prep path:**

```
/cortex-lifecycle:discovery <topic>          (optional — for topics not yet broken into tickets)
    → writes research + spec artifacts
    → creates backlog tickets with research: and spec: frontmatter

/cortex-lifecycle:refine <item>              (for each backlog ticket you want to run overnight)
    → Clarify → Research → Spec phases (interactive, ~15 min)
    → produces cortex/lifecycle/{slug}/spec.md
    → sets status: refined on the backlog item

/cortex-overnight:overnight             → select features, approve plan, launch
```

`/cortex-lifecycle:refine` is the dedicated prep tool for overnight: it stops at spec, writes `status: refined`,
and does not proceed to plan or implement. Run `/cortex-lifecycle:build <feature>` after it when you want to
carry that same single feature through plan → implement → review → complete interactively.

See [Interactive Phases Guide](interactive-phases.md) for details on what `/cortex-lifecycle:refine` asks
during each phase and how artifacts flow to the overnight runner.

`plan.md` is generated automatically by the orchestrator on demand — you don't need to
run `/cortex-lifecycle:build plan` before an overnight session.

---

## The Planning Phase

Run `/cortex-overnight:overnight` to start the interactive planning session. The skill walks five steps:

### 1. Select eligible features

`select_overnight_batch()` scans `cortex/backlog/NNN-*.md`, parses YAML frontmatter, applies
the readiness gate, and scores eligible items using a weighted algorithm:

- **Dependency structure** — unblocked features rank higher
- **Priority** — critical > high > medium > low
- **Tag cohesion** — features sharing knowledge domain cluster into the same batch
  to reduce context-switching overhead across batches
- **Type routing** — bugs, features, and chores can be separated into different batches

Items are grouped into **batches** (rounds). Each batch runs as a unit; batches execute
sequentially, and features within a batch execute in parallel.

### 2. Present selection summary

The skill shows:
- How many eligible items exist and how many batches they form
- Per-batch breakdown (batch number, batch context domain, feature titles)
- Ineligible items with their reasons

### 3. Review and adjust the session plan

The rendered plan includes:

- Features table: round assignment, type, priority, pre-work status
- Execution strategy: number of rounds, estimated duration
- Risk assessment: file overlap warnings, dependency concerns
- Stop conditions

You can adjust before approving:
- **Remove features**: exclude specific items; the plan re-renders automatically

### 4. Launch

On approval, the skill:

1. Writes `cortex/lifecycle/overnight-plan.md` — the session plan is immutable from this point (per-feature `plan.md` files are generated later by the orchestrator if missing)
2. Initializes `cortex/lifecycle/overnight-state.json` with session ID (`overnight-YYYY-MM-DD-HHmm`), feature statuses, round assignments, and phase `executing`
3. Creates git integration branch `overnight/{session_id}`
4. Extracts and commits batch spec sections (if applicable)
5. Logs `SESSION_START` to the event log
6. Prints the runner command

You then run `cortex overnight start` in a terminal (or a separate Ghostty/tmux window). That's it for the evening.

---

## The Deferral System

When a pipeline worker encounters a question it cannot resolve without human input, it
does **not** block the entire session. Instead it defers the question:

| Severity | Meaning | Worker behavior | Feature status |
|----------|---------|-----------------|----------------|
| `blocking` | Decision required to proceed | Writes deferral, stops work | `paused` |
| `non-blocking` | Made a reasonable default; validate later | Writes deferral, **continues and commits** | Work continues |
| `informational` | Something unexpected found; FYI only | Writes deferral, continues | Work continues |

Deferral files are written to `deferred/{feature-slug}-q{NNN}.md`. The morning report
surfaces them grouped by severity. `/cortex-overnight:morning-review` presents blocking questions first
and lets you answer them before proceeding to feature close-out.

**Important: non-blocking deferrals mean committed code, not just a logged note.**
When a worker classifies a deferral as non-blocking, it has already written and committed
code based on its "reasonable default" assumption. By morning, that assumption may be
built upon by other tasks in the same feature. If the default was wrong, you are
reversing committed git history — not answering a question before work begins. Treat
non-blocking deferrals in the morning report as code review items, not informational
messages.

---

## The Morning Review

Run `/cortex-overnight:morning-review` the morning after an overnight session.

The skill:

1. **Reads `cortex/lifecycle/morning-report.md`** — the full session summary
2. **Walks each report section** in order (executive summary, feature outcomes, deferred questions)
3. **Presents deferred questions** for you to answer; answers are written back and features can resume
4. **Advances completed lifecycles** — features marked merged get their `events.log` closed out
5. **Archives closed backlog items** — resolved items move to `cortex/backlog/archive/`

The session PR (from `overnight/{session_id}` to `main`) is created automatically at
session end. `/cortex-overnight:morning-review` surfaces its URL so you can review and merge.

> For runner internals, state files, and recovery procedures, see [overnight-operations.md](overnight-operations.md).

---

## Command Reference

| Command | What it does |
|---------|-------------|
| `cortex overnight start` | Launch runner as a detached Python process (no tmux) |
| `cortex overnight start --max-rounds 5` | Launch with round cap |
| `just overnight-run` | Launch runner in foreground (useful for debugging). Contributor-only — needs a cortex-command clone |
| `cortex overnight status` | Print session status (`--format json` for machine-readable) |
| `cortex overnight logs` | Tail the active session's event log |
| `just overnight-smoke-test` | Verify worker commit round-trip (pre-launch sanity check). Contributor-only — needs a cortex-command clone |
| `/cortex-overnight:overnight resume` | Check state and relaunch a paused session |
| `/cortex-overnight:morning-review` | Morning close-out: walk report, answer deferrals, close features |

---

## Best Practices

### Session size

The runner scales well — you can queue as many features as you like. There is no recommended upper limit.

### What to prepare the night before

- Run `/cortex-backlog:backlog pick` → `/cortex-lifecycle:refine <item>` for each target feature
- `/cortex-lifecycle:refine` runs Clarify → Research → Spec and sets `status: refined` — takes ~15 min per feature
- Verify `cortex/lifecycle/{slug}/spec.md` exists: `ls cortex/lifecycle/*/spec.md`
- Contributors working from a cortex-command clone can run `just overnight-smoke-test` once to verify the toolchain is healthy

### Morning workflow

Don't merge the overnight PR directly from GitHub. Run `/cortex-overnight:morning-review` first — it
closes lifecycle artifacts and archives backlog items in the right order. Then merge.

### If something goes wrong mid-session

- Inspect the runner: `cortex overnight status` (and `cortex overnight logs <session-id>` to tail the events log)
- If stalled: send SIGINT/SIGTERM to the runner process to exit gracefully. Then `/cortex-overnight:overnight resume` + `cortex overnight start --state <path> --time-limit <seconds>`
- Check `deferred/` for blocking questions that paused features

### Readiness gate: file existence, not quality

The readiness gate checks that `research:` and `spec:` paths exist on disk — it does
not evaluate their content. A two-sentence spec passes. A six-month-old research file
passes. Quality of the artifacts is your responsibility before setting a feature to
`status: refined`. Features with thin specs are the most common source of blocking
deferrals and plan-generation failures during overnight execution.

---

## Overnight vs interactive refine + build

Both are development orchestration paths — they differ in interactivity and
required preparation:

| | Interactive (`refine` + `build`) | Overnight |
|--|-----------|-----------|
| **User present** | Throughout all phases | Approval only |
| **Features** | Single | 2+ (fully prepared) |
| **Research needed** | `refine` runs it | Must exist already |
| **Spec needed** | `refine` runs it | Must exist already |
| **Plan** | `build` runs it | Auto-generated if missing |
| **Execution** | Interactive | Python runner (detached fork) |
| **Resume** | `/cortex-lifecycle:build resume` | `/cortex-overnight:overnight resume` |
| **Morning close-out** | Manual or `/cortex-lifecycle:build complete` | `/cortex-overnight:morning-review` |

**Choose overnight when**: You have a backlog of prepared features and want to make
progress while not at your computer.

**Choose interactive `refine` + `build` when**: You're working on a single feature and want to
stay in the loop across clarify → research → specify, then plan → implement → review → complete.
