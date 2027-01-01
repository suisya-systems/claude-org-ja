#!/usr/bin/env bash
# Run the tests on this machine; mark only a commit that passed. See docs/local-tests.md.
#   scripts/local-tests.sh run <commit>
#   scripts/local-tests.sh mark <full SHA> --repo <OWNER/REPO>
set -uo pipefail

# The only line to change per repository: the command that runs all tests.
TEST_COMMAND=''

die() { echo "FAILED: $*" >&2; exit 1; }
usage() { echo "usage: $0 run <commit> | mark <full SHA> --repo <OWNER/REPO>" >&2; exit 2; }

clean_at() { # <sha>: HEAD is that commit and no file is edited or untracked (ignored files stay)
    local out
    [ "$(git rev-parse HEAD)" = "$1" ] &&
        out=$(git status --porcelain --untracked-files=normal --ignore-submodules=none) && [ -z "$out" ]
}

post() { # <owner/repo> <sha> <state> <description>
    gh api "repos/$1/statuses/$2" -f state="$3" -f context=local-tests -f description="$4" >/dev/null
}

# A commit that was marked and then fails must not keep its success mark on GitHub.
fail() { # <sha> <reason>
    local repo
    if [ -f "$records/$1.marked" ]; then
        while read -r repo; do
            post "$repo" "$1" failure "failed on a later local run" ||
                echo "WARNING: could not withdraw the success mark of $1 on $repo" >&2
        done <"$records/$1.marked"
        echo "NOTE: a CI run that already passed stays green. Re-run it, and do not merge this commit." >&2
    fi
    die "$2"
}

run() {
    local sha record
    sha=$(git rev-parse --verify -q "${1:-HEAD}^{commit}") || die "no such commit: ${1:-}"
    record=$records/$sha
    rm -f "$record"
    clean_at "$sha" || die "check out $sha first, with no edited or untracked files"
    bash -e -o pipefail -c "$TEST_COMMAND" </dev/null || fail "$sha" "the tests failed"
    clean_at "$sha" || fail "$sha" "the working copy changed while the tests ran"
    mkdir -p "$records" && printf '%s\n' "$TEST_COMMAND" >"$record" || die "cannot write $record"
    echo "PASSED: $sha"
    echo "after the push: $0 mark $sha --repo <OWNER/REPO>"
}

mark() {
    local sha=${1:-} repo=
    [ "${2:-}" = --repo ] && repo=${3:-}
    [[ $sha =~ ^[0-9a-f]{40}$ && $repo =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || usage
    [ -f "$records/$sha" ] || die "no passed run is recorded for $sha; run it first"
    [ "$(cat "$records/$sha")" = "$TEST_COMMAND" ] || die "TEST_COMMAND changed since the run; run again"
    # Noted before posting: a mark that may be there is withdrawn by a later failed run.
    echo "$repo" >>"$records/$sha.marked" || die "cannot write $records/$sha.marked"
    post "$repo" "$sha" success "all tests passed locally" || die "could not post the mark"
    echo "MARKED: $sha"
}

[ -n "$TEST_COMMAND" ] || die "set TEST_COMMAND at the top of $0"
cd "$(git rev-parse --show-toplevel)" || die "not in a git working copy"
# Inside .git: never committed, shared by the worktrees of this repository only.
records=$(cd "$(git rev-parse --git-common-dir)" && pwd)/local-tests || die "cannot find .git"

case ${1:-} in
    run) run "${2:-}" ;;
    mark) shift; mark "$@" ;;
    *) usage ;;
esac
