#!/usr/bin/env bash
# Close an implementation batch into main: guards, canonical validation, push,
# --no-ff merge through a temporary worktree, push, ancestry verification.
#
# Usage: scripts/evo-sync-main.sh [--dry-run] [branch]
#   branch  defaults to the current branch. Never merges from main itself.
#   --dry-run runs every guard and the full validation without pushing/merging.
#
# Safety: refuses a dirty tree; never rewrites shared history; never force-pushes;
# the caller's worktree is never switched or left on a different branch.
set -euo pipefail

REPO="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "not inside a git repository" >&2; exit 2; }
cd "$REPO"

DRY_RUN=0
if [[ "${1:-}" == "--dry-run" ]]; then DRY_RUN=1; shift; fi
BRANCH="${1:-$(git rev-parse --abbrev-ref HEAD)}"
CURRENT_BRANCH="$(git rev-parse --abbrev-ref HEAD)"

fail() { echo "evo-sync-main: $*" >&2; exit 1; }

[[ "$BRANCH" != "main" ]] || fail "refusing to merge main into itself; run this from a batch branch"
git rev-parse --verify "$BRANCH" >/dev/null 2>&1 || fail "branch not found: $BRANCH"
[[ -z "$(git status --porcelain)" ]] || fail "working tree is dirty; commit or stash before syncing"

git fetch origin --quiet
git fetch origin main:main --quiet 2>/dev/null || true  # local ref convenience; never checked out here

BEHIND="$(git rev-list --count "$BRANCH"..origin/main)"
AHEAD="$(git rev-list --count origin/main.."$BRANCH")"
echo "branch $BRANCH: $AHEAD ahead of, $BEHIND behind origin/main"

if [[ "$BEHIND" -gt 0 ]]; then
    # The synchronization merge needs $BRANCH checked out somewhere clean.
    # Doing it in the caller's worktree only when it is already there keeps
    # the caller's checkout undisturbed otherwise.
    if [[ "$CURRENT_BRANCH" == "$BRANCH" ]]; then
        if [[ "$DRY_RUN" -eq 1 ]]; then
            echo "dry-run: would merge origin/main into $BRANCH first"
        else
            echo "synchronizing $BRANCH with origin/main"
            git merge --no-edit origin/main -m "Merge origin/main into $BRANCH" || {
                git merge --abort || true
                fail "merge of origin/main into $BRANCH conflicts; resolve manually, then re-run"
            }
            git push origin "$BRANCH" --quiet
        fi
    else
        fail "$BRANCH is $BEHIND behind origin/main and not checked out here; check out $BRANCH (or merge origin/main into it) and re-run"
    fi
fi

echo "running canonical validation (bash scripts/evo-validate.sh)"
bash scripts/evo-validate.sh || fail "validation failed; fix before merging"

if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "dry-run: guards and validation passed; no push, no merge performed"
    exit 0
fi

git push origin "$BRANCH" --quiet

TMP="$(mktemp -d)"
cleanup() { git worktree remove --force "$TMP/repo" >/dev/null 2>&1 || true; rmdir "$TMP" >/dev/null 2>&1 || true; }
trap cleanup EXIT
git worktree add --quiet --detach "$TMP/repo" origin/main
(
    cd "$TMP/repo"
    git merge --no-ff "$BRANCH" -m "Merge branch '$BRANCH' into main" >/dev/null
    git push origin HEAD:main --quiet
)
MERGE_SHA="$(git -C "$TMP/repo" rev-parse HEAD)"

git fetch origin --quiet
git merge-base --is-ancestor "$MERGE_SHA" origin/main || fail "origin/main does not contain the merge commit"
echo "merged $BRANCH into main: $MERGE_SHA"
echo "verification: origin/main contains $MERGE_SHA"
if command -v gh >/dev/null 2>&1; then gh run list --branch main --limit 1 2>/dev/null || true; fi
echo "next: make the build available with scripts/evo-update-build.sh"
