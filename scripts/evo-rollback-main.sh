#!/usr/bin/env bash
# Recover main after a bad merge: revert the merge commit (-m 1), validate, push.
# Fix-forward is always an alternative; this script exists so recovery is one
# command and never a history rewrite.
#
# Usage: scripts/evo-rollback-main.sh <merge-sha>
#
# Safety: refuses unknown/non-main commits; aborts on revert conflicts and
# advises fix-forward; never rewrites history; never force-pushes.
set -euo pipefail

REPO="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "not inside a git repository" >&2; exit 2; }
cd "$REPO"

SHA="${1:-}"
[[ -n "$SHA" ]] || { echo "usage: evo-rollback-main.sh <merge-sha>" >&2; exit 2; }

fail() { echo "evo-rollback-main: $*" >&2; exit 1; }

git fetch origin --quiet
git rev-parse --verify "${SHA}^{commit}" >/dev/null 2>&1 || fail "unknown commit: $SHA"
FULL_SHA="$(git rev-parse "${SHA}^{commit}")"
git merge-base --is-ancestor "$FULL_SHA" origin/main || fail "$FULL_SHA is not an ancestor of origin/main"

echo "reverting merge $FULL_SHA:"
git log -1 --format='  %h %s (%an, %ad)' "$FULL_SHA"

TMP="$(mktemp -d)"
cleanup() { git worktree remove --force "$TMP/repo" >/dev/null 2>&1 || true; rmdir "$TMP" >/dev/null 2>&1 || true; }
trap cleanup EXIT
git worktree add --quiet --detach "$TMP/repo" origin/main
(
    cd "$TMP/repo"
    if ! git revert --no-edit -m 1 "$FULL_SHA" >/dev/null; then
        git revert --abort || true
        echo "REVERT-CONFLICT" >"$TMP/conflicted"
        exit 1
    fi
    echo "running canonical validation on the reverted tree"
    bash scripts/evo-validate.sh
    git push origin HEAD:main --quiet
) || {
    if [[ -f "$TMP/conflicted" ]]; then
        fail "revert conflicts with current main; do not force anything — fix forward on a branch and merge via evo-sync-main.sh"
    fi
    fail "revert or validation failed; main is untouched"
}

REVERT_SHA="$(git -C "$TMP/repo" rev-parse HEAD 2>/dev/null || true)"
git fetch origin --quiet
if [[ -n "$REVERT_SHA" ]] && git merge-base --is-ancestor "$REVERT_SHA" origin/main; then
    echo "revert pushed: $REVERT_SHA (main recovered; the reverted commit stays in history)"
else
    echo "revert completed locally but origin/main verification is inconclusive — inspect before trusting" >&2
    exit 1
fi
echo "record the regression and its resolution in docs/DEVELOPMENT-CONTINUITY.md"
