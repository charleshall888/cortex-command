"""Stateful recovery + routing verb for the lifecycle Complete phase.

``cortex-lifecycle-complete-route <slug>`` reproduces ``complete.md`` Step 7's
strict-order PR-state branch state machine and emits a single compact-JSON
verdict on stdout::

    {"route": ..., "terminal": ..., "continue_to": ..., "message": ...,
     "pr_state": ..., "pr_url": ..., "pr_number": ..., "head_branch": ...}

(plus ``candidates`` on the ``orphan_ambiguous`` route).

It is **not** a pure read-only classifier and must NOT be wired into
latency-sensitive or speculative surfaces (statusline, dashboard, hooks).
Two kinds of side effect occur:

* network ``gh`` calls (``gh auth status`` / ``gh pr list`` / ``gh pr view``);
* a single conditional write — the Branch-3 single-match ``pr.json``
  reconstruction (tempfile + ``os.replace`` in the lifecycle dir), idempotent
  across sequential re-invocations (once ``pr.json`` exists Branch 3 no longer
  fires).

Structure is modelled on ``_cli_detect_phase`` / ``detect_lifecycle_phase``
(``cortex_command/common.py``): a classifier function plus a thin
``main(argv) -> int`` that serializes the verdict with
``json.dumps(..., separators=(",", ":")) + "\\n"``.

Path resolution uses **two deliberate anchors**. ``main()`` resolves the
invoking checkout with ``_resolve_user_project_root_from_cwd()`` and hands it
to ``classify(slug, root)``; *root* answers only tree questions — ``git show
HEAD:``, ``git status``, the commit-artifacts config — which are about *this*
working tree. The shared artifacts (``events.log`` / ``pr.json``) are anchored
inside ``classify`` at ``log_resolver.resolve_verdict_root(slug)``: the
main-root resolver every appending verb uses (#484), validated to actually
hold ``cortex/lifecycle/{slug}`` before it is trusted, else falling back to the
CWD walk. Reading the artifacts from a root that does not hold this lifecycle
makes "no artifacts" indistinguishable from "fresh lifecycle" — which routed a
still-open-PR feature to ``on_main``/step9 and silently completed unmerged
work.

Exit codes: non-zero **only** on a usage error (missing slug) or an
unresolvable project root. Every ``gh`` failure routes to Branch 4a
(``pr_state: "unknown"``) with exit 0 — never a traceback.

Route enumeration and the ``{terminal, continue_to, pr_state}`` triple per
route::

    wontfix                 True   None    ""
    already_complete        False  step12  ""
    on_main                 False  step9   ""
    first_run               False  step1   ""
    orphan_ambiguous        False  None    ""        (+ candidates)
    pr_unknown   (4a)       True   None    "unknown"
    pr_not_found (4b)       True   None    ""
    pr_open      (4c)       True   None    "OPEN"
    merged_dirty (4d)       True   None    "MERGED"
    merged_clean_ancestor   False  step8   "MERGED"  (4e)
    merged_not_ancestor     True   None    "MERGED"  (4f)
    pr_closed    (4g)       True   None    "CLOSED"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

from cortex_command.common import (
    CortexProjectRootError,
    _resolve_user_project_root_from_cwd,
)
from cortex_command.lifecycle.log_resolver import resolve_verdict_root
from cortex_command.lifecycle_config import read_commit_artifacts

_GIT_TIMEOUT = 10
_GH_TIMEOUT = 30


# ---------------------------------------------------------------------------
# Subprocess helpers (graceful degradation — any failure maps to None)
# ---------------------------------------------------------------------------


def _run(
    cmd: list[str],
    cwd: Optional[str] = None,
    timeout: int = _GH_TIMEOUT,
) -> Optional[subprocess.CompletedProcess]:
    """Run *cmd*, returning the CompletedProcess or None on exec failure."""
    try:
        return subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _git_out(args: list[str], cwd: Optional[str] = None) -> Optional[str]:
    """Return git stdout on exit 0, else None (exec failure or non-zero)."""
    proc = _run(["git"] + args, cwd=cwd, timeout=_GIT_TIMEOUT)
    if proc is None or proc.returncode != 0:
        return None
    return proc.stdout


def _git_rc(args: list[str], cwd: Optional[str] = None) -> Optional[int]:
    """Return git's returncode, or None on exec failure.

    Used for ``merge-base --is-ancestor`` where the returncode is the answer.
    """
    proc = _run(["git"] + args, cwd=cwd, timeout=_GIT_TIMEOUT)
    if proc is None:
        return None
    return proc.returncode


def _current_branch() -> str:
    """Resolve the current branch name; "" on any failure (safe default)."""
    out = _git_out(["rev-parse", "--abbrev-ref", "HEAD"])
    return out.strip() if out else ""


def _find_slug_worktree(slug: str) -> Optional[str]:
    """Existence predicate: the ``interactive/{slug}`` worktree path, or None.

    Matches on branch ``refs/heads/interactive/{slug}`` first, then on a path
    containing ``interactive-{slug}`` / ``interactive/{slug}``. Returning
    ``Optional[str]`` is the point: ``_resolve_worktree_path`` needs *a path*
    and layers fallbacks on top, while the ``on_main`` short-circuit needs to
    tell "no worktree for this slug" from "some path", which a
    fallback-flattened result can no longer express.

    Fails open — a missing/failing ``git worktree list`` (``_git_out`` returns
    ``None``) yields ``None``, the same answer as "no worktree", so the
    never-crash contract holds and ``on_main`` keeps firing as it did before
    the guard.
    """
    out = _git_out(["worktree", "list", "--porcelain"])
    if not out:
        return None
    blocks: list[tuple[str, Optional[str]]] = []
    path: Optional[str] = None
    branch: Optional[str] = None
    for line in out.splitlines() + [""]:
        if line.startswith("worktree "):
            path = line[len("worktree "):].strip()
            branch = None
        elif line.startswith("branch "):
            branch = line[len("branch "):].strip()
        elif not line.strip():
            if path:
                blocks.append((path, branch))
            path, branch = None, None
    target = f"refs/heads/interactive/{slug}"
    for p, b in blocks:
        if b == target:
            return p
    for p, b in blocks:
        if f"interactive-{slug}" in p or f"interactive/{slug}" in p:
            return p
    return None


def _resolve_worktree_path(slug: str, root: Path) -> str:
    """Resolve the worktree path for *slug* across all completion paths.

    Prefers the ``interactive/{slug}`` worktree (``_find_slug_worktree``). If
    no such worktree exists (the feature-branch / on-main path — the same case
    Step 8's prefix-check skips), falls back to the current checkout root
    (``git rev-parse --show-toplevel``), then finally to *root*. The result is
    always non-empty so the 4d/4f dirty/ancestor guards run against a real
    path rather than silently defaulting to clean.
    """
    match = _find_slug_worktree(slug)
    if match:
        return match
    top = _git_out(["rev-parse", "--show-toplevel"])
    if top and top.strip():
        return top.strip()
    return str(root)


def _atomic_write_json(path: Path, obj: dict) -> None:
    """Atomically write *obj* as JSON to *path* (tempfile + os.replace).

    The tempfile is created in *path*'s parent directory so ``os.replace`` is
    atomic within a single filesystem (per ``complete.md`` Step 4).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# gh helpers
# ---------------------------------------------------------------------------


def _gh_repo() -> str:
    """Resolve ``owner/name`` for the current origin; "" on any failure.

    Mirrors complete.md Step 4's ``gh repo view --json nameWithOwner`` so a
    Branch-3 reconstruction locks the repo into ``pr.json`` for the subsequent
    Branch-4 ``--repo`` query.
    """
    gh = shutil.which("gh")
    if gh is None:
        return ""
    proc = _run([gh, "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"])
    if proc is None or proc.returncode != 0:
        return ""
    return (proc.stdout or "").strip()


def _orphan_probe(slug: str) -> dict:
    """Run the Branch-3 orphan-PR probe across both picker branch patterns.

    Queries ``interactive/{slug}`` first; only when that query succeeds with
    zero matches does it fall back to ``feature/{slug}``. The lifecycle's
    branch picker produces both shapes, so probing only ``interactive/{slug}``
    left a recovery gap: a gh-error halt (pr.json never written) followed by
    re-invocation on a ``feature/{slug}`` branch would find zero matches and
    loop back into ``gh pr create`` on a branch that already has an open PR.

    Returns ``{"error": bool, "matches": list, "head_branch": str}``.
    ``head_branch`` is the pattern whose query produced ``matches`` (the first
    pattern when there are no matches or the probe errors). ``error`` is True
    when gh is absent or a probe call fails (routes to Branch 4a unknown) —
    behavior is unchanged from before when the interactive pattern already
    matches or errors, since the feature-pattern fallback is only attempted
    after an error-free, zero-match interactive query.
    """
    gh = shutil.which("gh")
    interactive_head = f"interactive/{slug}"
    if gh is None:
        return {"error": True, "matches": [], "head_branch": interactive_head}
    for head_branch in (interactive_head, f"feature/{slug}"):
        proc = _run([
            gh, "pr", "list",
            "--head", head_branch,
            "--state", "all",
            "--json", "number,state,mergedAt",
            "--limit", "5",
        ])
        if proc is None or proc.returncode != 0:
            return {"error": True, "matches": [], "head_branch": head_branch}
        try:
            data = json.loads(proc.stdout or "[]")
        except json.JSONDecodeError:
            data = []
        if not isinstance(data, list):
            data = []
        if data:
            return {"error": False, "matches": data, "head_branch": head_branch}
    return {"error": False, "matches": [], "head_branch": interactive_head}


def _reconstruct_pr_json(
    slug: str, lifecycle_dir: Path, match: dict, head_branch: str
) -> dict:
    """Reconstruct ``pr.json`` from a single orphan-probe match (Branch 3·one).

    The probe response carries only ``number``/``state``/``mergedAt``;
    *head_branch* is the ``--head`` pattern whose query produced *match*
    (``interactive/{slug}`` or ``feature/{slug}`` — see ``_orphan_probe``),
    and the repo is resolved via ``gh repo view`` (Step-4 pattern). ``url``
    and ``opened_at`` are not present in the probe response and are left
    empty.
    """
    number = match.get("number") if isinstance(match, dict) else None
    repo = _gh_repo()
    pr_obj = {
        "number": number,
        "url": "",
        "head_branch": head_branch,
        "opened_at": "",
        "repo": repo,
    }
    _atomic_write_json(lifecycle_dir / "pr.json", pr_obj)
    return pr_obj


# ---------------------------------------------------------------------------
# Branch-2 read-only signal helpers (H / committable)
# ---------------------------------------------------------------------------


def _head_has_feature_complete(slug: str, root: Path) -> bool:
    """H: True iff HEAD's events.log contains a feature_complete row.

    Uses git-top-relative path resolution via ``git rev-parse --show-prefix``
    because ``git show <rev>:<path>`` resolves ``<path>`` against the
    repository top-level, not the cwd.  A root-relative literal fails with
    exit 128 when *root* is a subdirectory of the git repo — the layout that
    ``_resolve_user_project_root_from_cwd`` explicitly supports.

    A ``None`` from either call (exit 128 / no commits / git-absent) yields
    ``False``; the parse uses the same tolerant line-wise ``json.loads``
    (skip-on-``JSONDecodeError``) as the working-tree scan in ``classify()``,
    so a torn final row is treated identically by both.
    """
    prefix = _git_out(["rev-parse", "--show-prefix"], cwd=str(root))
    if prefix is None:
        return False
    prefix = prefix.strip()  # "" when root == git-top; "sub/" otherwise
    path_in_git = f"{prefix}cortex/lifecycle/{slug}/events.log"
    text = _git_out(["show", f"HEAD:{path_in_git}"], cwd=str(root))
    if text is None:
        return False
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(ev, dict) and ev.get("event") == "feature_complete":
            return True
    return False


def _drift_files_from_review(review_md: Path) -> list[str]:
    """Extract drift-requirements file paths from review.md's §4a section.

    Scans the ``## Suggested Requirements Update`` section for ``**File**:``
    lines and returns their values as a list.  Returns ``[]`` when the file is
    absent, unreadable, or the section is missing.  Inlined (no external
    backlog-parsing import) to keep the routing path lightweight.
    """
    if not review_md.is_file():
        return []
    try:
        text = review_md.read_text(errors="replace")
    except OSError:
        return []
    paths: list[str] = []
    in_section = False
    for line in text.splitlines():
        if re.match(r"^#{1,4}\s+Suggested Requirements Update", line):
            in_section = True
            continue
        if in_section and re.match(r"^#{1,4}\s+", line):
            in_section = False
        if in_section:
            m = re.search(r"\*\*File\*\*:\s*(.+)", line)
            if m:
                paths.append(m.group(1).strip())
    return paths


def _finalization_committable(slug: str, root: Path) -> bool:
    """Return True iff the finalization stage-set has pending changes.

    Runs ``git status --porcelain --`` over a pathspec list scoped to the
    finalization set: the lifecycle dir, ``cortex/backlog/index.md`` (the
    generated backlog write-back proxy), and any drift-requirements paths
    recorded in ``review.md``.  Degrades to ``False`` on any git failure.

    The probe is read-only (no ``git add``; Req 1b preserved) and never
    pathspec-less (no over-detection of unrelated dirty files).  Uses
    ``cwd=str(root)`` so pathspecs are correctly root-relative for
    ``git status`` (unlike ``git show``, which resolves against git-top).
    """
    lifecycle_pathspec = f"cortex/lifecycle/{slug}/"
    index_pathspec = "cortex/backlog/index.md"
    review_md = root / "cortex" / "lifecycle" / slug / "review.md"
    drift = _drift_files_from_review(review_md)
    pathspecs = [lifecycle_pathspec, index_pathspec] + drift
    out = _git_out(
        ["status", "--porcelain", "--"] + pathspecs,
        cwd=str(root),
    )
    if out is None:
        return False
    return bool(out.strip())


# ---------------------------------------------------------------------------
# Route construction
# ---------------------------------------------------------------------------


def _base_result() -> dict:
    return {
        "route": "",
        "terminal": True,
        "continue_to": None,
        "message": "",
        "pr_state": "",
        "pr_url": "",
        "pr_number": None,
        "head_branch": "",
    }


def _route_4a(result: dict) -> dict:
    """Branch 4a — gh unavailable / unauthenticated / network error."""
    result["route"] = "pr_unknown"
    result["terminal"] = True
    result["continue_to"] = None
    result["pr_state"] = "unknown"
    result["message"] = (
        "PR state unknown; gh unauthenticated or network error; "
        "retry later. (Worktree retained.)"
    )
    return result


def _route_4b(result: dict, slug: str, root: Path, number) -> dict:
    """Branch 4b — gh resolved the query but the PR was not found."""
    path = _resolve_worktree_path(slug, root)
    result["route"] = "pr_not_found"
    result["terminal"] = True
    result["continue_to"] = None
    result["pr_state"] = ""
    result["message"] = (
        f"PR {number} referenced in pr.json was not found on GitHub. "
        "The PR may have been deleted. "
        f"Run `git worktree remove {path}` manually if appropriate, "
        "or restore the PR. (Worktree retained.)"
    )
    return result


# ---------------------------------------------------------------------------
# Branch 4 — query PR state via gh pr view
# ---------------------------------------------------------------------------


def _branch4(result: dict, slug: str, root: Path, pr_obj: dict, lifecycle_dir: Path) -> dict:
    number = pr_obj.get("number")
    url = pr_obj.get("url", "") or ""
    repo = pr_obj.get("repo", "") or ""
    head_branch = pr_obj.get("head_branch", "") or ""

    result["pr_url"] = url
    result["pr_number"] = number
    result["head_branch"] = head_branch

    gh = shutil.which("gh")
    if gh is None:
        return _route_4a(result)

    auth = _run([gh, "auth", "status"])
    if auth is None or auth.returncode != 0:
        return _route_4a(result)

    view_cmd = [gh, "pr", "view", str(number), "--json", "state,mergedAt"]
    if repo:
        view_cmd += ["--repo", repo]
    view = _run(view_cmd)
    if view is None or view.returncode != 0:
        stderr = (view.stderr if view is not None else "") or ""
        low = stderr.lower()
        if "could not resolve to a pullrequest" in low or "graphql: not found" in low:
            return _route_4b(result, slug, root, number)
        return _route_4a(result)

    try:
        data = json.loads(view.stdout or "{}")
    except json.JSONDecodeError:
        return _route_4a(result)
    if not isinstance(data, dict):
        return _route_4a(result)
    state = data.get("state")

    # 4c — OPEN
    if state == "OPEN":
        result["route"] = "pr_open"
        result["terminal"] = True
        result["continue_to"] = None
        result["pr_state"] = "OPEN"
        result["message"] = f"PR open at {url}; merge first."
        return result

    # 4d / 4e / 4f — MERGED
    if state == "MERGED":
        result["pr_state"] = "MERGED"
        path = _resolve_worktree_path(slug, root)
        status = _git_out(["status", "--porcelain"], cwd=path)
        # Conservative: a failed status check counts as dirty (do not auto-clean).
        dirty = (status is None) or bool(status.strip())
        if dirty:
            result["route"] = "merged_dirty"
            result["terminal"] = True
            result["continue_to"] = None
            result["message"] = f"uncommitted changes at {path}; resolve first."
            return result
        rc = _git_rc(
            ["merge-base", "--is-ancestor", head_branch, "origin/main"],
            cwd=path,
        )
        if rc == 0:
            result["route"] = "merged_clean_ancestor"
            result["terminal"] = False
            result["continue_to"] = "step8"
            return result
        result["route"] = "merged_not_ancestor"
        result["terminal"] = True
        result["continue_to"] = None
        result["message"] = (
            "branch head is not in origin/main (possible squash with "
            "non-ancestor commit or fork-merge); refusing cleanup until "
            f"verified. Run `git worktree remove {path}` manually to override."
        )
        return result

    # 4g — CLOSED without merge
    if state == "CLOSED":
        result["pr_state"] = "CLOSED"
        path = _resolve_worktree_path(slug, root)
        result["route"] = "pr_closed"
        result["terminal"] = True
        result["continue_to"] = None
        result["message"] = (
            f"PR {url} was closed without merging. Either reopen and merge, "
            f"run `git worktree remove {path}` manually to abandon, or invoke "
            f"`/cortex-lifecycle:build wontfix {slug}` if appropriate. "
            "(Worktree retained.)"
        )
        return result

    # Unrecognized state → degrade to unknown rather than mis-route.
    return _route_4a(result)


# ---------------------------------------------------------------------------
# classify — the strict-order state machine
# ---------------------------------------------------------------------------


def classify(slug: str, root: Path) -> dict:
    """Classify the Complete-phase route for *slug* under *root*.

    Strict order, first match wins: Branch 1 (feature_wontfix) → Branch 2
    (feature_complete) → on-main short-circuit / Branch 3 (pr.json absent
    orphan probe) → Branch 4 (gh pr view).
    """
    # Two anchors, deliberately: the shared artifacts (events.log, pr.json)
    # follow ``resolve_verdict_root`` because they are the lifecycle's single
    # copy — the one ``next``/``advance`` append to (#484) — and a verdict read
    # from a root that does not hold this lifecycle cannot tell "no artifacts"
    # from "fresh lifecycle", which routed an open-PR feature to on_main/step9.
    # *root* stays the invoking checkout and keeps answering tree questions
    # (``git show HEAD:``, ``git status``, commit-artifacts config), which are
    # about *this* working tree and are wrong if re-anchored elsewhere.
    # Guarded like ``record_pr_opened``'s call to the same resolver: its step-1
    # ``resolve_main_repo_root()`` can raise, and the never-crash contract holds
    # here only by the accident that ``main()``'s own root walk must already
    # have succeeded. Falling back to the invoking checkout keeps that explicit.
    try:
        artifact_root = resolve_verdict_root(slug)
    except CortexProjectRootError:
        artifact_root = root
    lifecycle_dir = artifact_root / "cortex" / "lifecycle" / slug
    pr_json = lifecycle_dir / "pr.json"
    events_log = lifecycle_dir / "events.log"
    # Branch 1 reads the archive when the live directory is gone, because that
    # is where its only producer puts the row: ``wontfix_cli`` moves the
    # directory to ``archive/<slug>`` and only then appends ``feature_wontfix``
    # (a code invariant — wontfix.md:9). Scanning the live path alone made
    # Branch 1 unreachable, and the fall-through is not benign: measured
    # 2026-08-19, ``complete-route`` on a wontfix'd slug returned
    # ``on_main``/``step9`` from the primary on main, which is Finalize — it
    # would mark the abandoned item complete and emit ``feature_complete``.
    # Off main it lands on ``first_run``/``step1`` and restarts the lifecycle.
    # Live-first ordering keeps slug reuse correct: a re-entered lifecycle has
    # its own live log and never consults the archived one.
    if not events_log.is_file():
        archived = (
            artifact_root / "cortex" / "lifecycle" / "archive" / slug / "events.log"
        )
        if archived.is_file():
            events_log = archived

    result = _base_result()

    # --- events.log scan (Branch 1 + Branch 2) ---
    wontfix_ts: Optional[str] = None
    complete_seen = False
    has_merge_anchor_row = False  # ∃ feature_complete row with merge_anchor=="merge"
    if events_log.is_file():
        try:
            content = events_log.read_text(errors="replace")
        except OSError:
            content = ""
        for line in content.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(ev, dict):
                continue
            etype = ev.get("event")
            if etype == "feature_wontfix" and wontfix_ts is None:
                wontfix_ts = ev.get("ts", "")
            elif etype == "feature_complete":
                # Shape-agnostic: match on the event key only (the 6-key merge
                # row and the 3-key close row alike), never on field count.
                complete_seen = True
                # Canonical convention: absent merge_anchor defaults to "review"
                # (metrics.py).  A missing-anchor row
                # is therefore NOT a retry trigger.
                if ev.get("merge_anchor", "review") == "merge":
                    has_merge_anchor_row = True

    # Branch 1 — feature_wontfix (precedes ALL pr.json / PR-state checks).
    if wontfix_ts is not None:
        result["route"] = "wontfix"
        result["terminal"] = True
        result["continue_to"] = None
        result["message"] = (
            f"lifecycle was wontfix'd at {wontfix_ts}; "
            "nothing to complete (worktree cleanup skipped)."
        )
        return result

    # Resolve current_branch up front so it is available for both Branch 2's
    # valid-retry-target guard and the Branch 3 / on-main logic below.
    current_branch = _current_branch()

    # Branch 2 — fire on (W ∨ H); short-circuit to already_complete for
    # genuinely-done states; fall through for a retryable interactive
    # finalization.
    #
    # W = complete_seen (working-tree row present)
    # H = feature_complete present in HEAD (via git show)
    #
    # A retryable interactive finalization is detected when ALL of:
    #   ¬H              — HEAD doesn't have the row (committed → done, not retry)
    #   has_merge_anchor_row — ∃ a working-tree row with merge_anchor=="merge"
    #                         (review-anchor / missing-anchor → "review" → done)
    #   read_commit_artifacts — commit-artifacts:true (false → deliberately
    #                           uncommitted → done)
    #   _finalization_committable — the finalization set has pending changes
    #                               (nothing pending → done; git failure → False
    #                               → done, safe direction)
    #   valid-retry-target — on main/master OR pr.json present (neither →
    #                        fall-through would land on first_run/step1,
    #                        restarting the lifecycle — strictly worse than
    #                        already_complete)
    #
    # Everything else is done: HEAD-present, review-anchor, missing-anchor,
    # commit-artifacts:false, not-committable, no retry target.
    _h = _head_has_feature_complete(slug, root)
    if complete_seen or _h:
        retryable = (
            not _h
            and has_merge_anchor_row
            and read_commit_artifacts(root)
            and _finalization_committable(slug, root)
            and (current_branch in {"main", "master"} or pr_json.is_file())
        )
        if not retryable:
            result["route"] = "already_complete"
            result["terminal"] = False
            result["continue_to"] = "step12"
            return result
        # Retryable: do NOT return — fall through to the existing Branch 3 /
        # Branch 4 logic (on_main → step9 on main; merged_dirty via pr.json).

    # Branch 3 / on-main short-circuit (pr.json absent).
    if not pr_json.is_file():
        if current_branch in ("main", "master") and _find_slug_worktree(slug) is None:
            # complete.md:21 — direct-to-main work has no PR; skip the orphan
            # probe and jump to Steps 9-12.
            #
            # Gated on worktree *absence*: between EnterWorktree and `gh pr
            # create` there is no pr.json anywhere, so from the primary on main
            # this arm finalized a feature that has no PR at all. When a
            # worktree for the slug exists the route falls through to the
            # Branch-3 orphan probe, which converges on "go create the PR"
            # (first_run) or refuses retryably (pr_unknown when gh is absent) —
            # both strictly better than silently completing unmerged work. No
            # new route value: the fall-through lands on existing arms.
            result["route"] = "on_main"
            result["terminal"] = False
            result["continue_to"] = "step9"
            return result
        probe = _orphan_probe(slug)
        if probe["error"]:
            return _route_4a(result)
        matches = probe["matches"]
        if len(matches) == 0:
            result["route"] = "first_run"
            result["terminal"] = False
            result["continue_to"] = "step1"
            return result
        if len(matches) > 1:
            # Stop-for-user-pick: surface candidates, write no pr.json. The
            # prose owns the pick + the re-run (kept affordance).
            result["route"] = "orphan_ambiguous"
            result["terminal"] = False
            result["continue_to"] = None
            result["candidates"] = matches
            return result
        # Exactly one — reconstruct pr.json then fall through to Branch 4.
        pr_obj = _reconstruct_pr_json(
            slug, lifecycle_dir, matches[0], probe["head_branch"]
        )
        return _branch4(result, slug, root, pr_obj, lifecycle_dir)

    # pr.json present → Branch 4.
    try:
        pr_obj = json.loads(pr_json.read_text(errors="replace"))
    except (OSError, json.JSONDecodeError):
        pr_obj = {}
    if not isinstance(pr_obj, dict):
        pr_obj = {}
    return _branch4(result, slug, root, pr_obj, lifecycle_dir)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cortex-lifecycle-complete-route",
        description=(
            "Classify the lifecycle Complete-phase route for a feature slug "
            "and emit a JSON verdict on stdout."
        ),
    )
    parser.add_argument("slug", help="Feature slug (e.g. my-feature)")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        root = _resolve_user_project_root_from_cwd()
    except CortexProjectRootError as exc:
        sys.stderr.write(f"cortex-lifecycle-complete-route: {exc}\n")
        return 1
    result = classify(args.slug, root)
    sys.stdout.write(json.dumps(result, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
