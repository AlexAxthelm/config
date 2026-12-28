#!/bin/sh
# Claude Code SessionStart hook: let the sandboxed agent commit in THIS worktree only.
#
# A linked worktree keeps its git metadata in the main repo's .git, outside the sandbox's
# writable project dir, so the default sandbox blocks commits. This writes exact grants for
# the current worktree and branch into the project's .claude/settings.local.json (globally
# gitignored). Claude Code picks the file up in the same session; tested 2026-12-21
# (docs/agents/internals.md).
#
# Granted: this worktree's metadata dir, shared objects, this branch's ref/reflog (+ locks)
#          and packed-refs.lock (git commit takes it).
# Denied:  shared config, config.worktree, commondir, hooks/, info/ and modules/, plus the
#          worktree's commondir, gitdir, config.worktree and modules/ (through any of them an
#          agent could make Alex's next git command run its code), and the checkout's .codex/
#          and .mcp.json (Codex hooks and MCP servers run outside the sandbox; Claude Code
#          protects its own .claude/ files itself).
# The grants don't narrow anything further: in a main checkout .git sits inside the writable
# project dir, and Claude Code grants the common .git to linked-worktree sessions itself.
# Denying the whole .git and carving these out was tried on 2026-12-25 and doesn't work:
# in a linked worktree the deny wins and blocks every commit. So agents can write the rest
# of .git (other branch refs included); only the denies above hold. Don't add the common
# dir itself to denyWrite. See docs/agents/internals.md.
# Grants from earlier runs under the same common dir are replaced; other entries are kept.
# Never blocks the session: it always exits 0. Outside a git repo it does nothing. If it
# can't write the grants, it tells the agent to stop, since the denies would be missing.

dir=${CLAUDE_PROJECT_DIR:-$PWD}
cd "$dir" 2>/dev/null || exit 0
gd=$(git rev-parse --path-format=absolute --git-dir 2>/dev/null) || exit 0
cd_=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || exit 0
br=$(git symbolic-ref -q --short HEAD 2>/dev/null) || br=""

# SessionStart output goes into the agent's context.
fail() {
  echo "Agent setup problem: the git sandbox protections for this worktree weren't written" \
    "($1). Git config and hooks may be writable. Stop: don't commit or touch .git, and tell" \
    "Alex that the sandbox-git-grants hook failed and the session needs fixing."
  exit 0
}

mkdir -p .claude 2>/dev/null || fail "couldn't create .claude"
# The system Python, not whatever python3 is on PATH: a mise shim there would load this
# checkout's mise config (which agents can edit) outside the sandbox before -I applies.
/usr/bin/python3 -I - "$dir/.claude/settings.local.json" "$gd" "$cd_" "$br" "$dir" <<'PY' || fail "the settings writer failed"
import json, os, sys, tempfile
path, gd, cd, br, top = sys.argv[1:]
# Only a missing file starts empty. An unreadable or invalid one fails (and the hook tells
# the agent), rather than being replaced and losing what else it holds.
try:
    with open(path) as f:
        cfg = json.load(f)
except FileNotFoundError:
    cfg = {}
if not isinstance(cfg, dict):
    sys.exit("settings.local.json is not a JSON object")
fs = cfg.setdefault("sandbox", {}).setdefault("filesystem", {})

allow = [gd, f"{cd}/objects", f"{cd}/packed-refs.lock"]
if br:
    for base in (f"{cd}/refs/heads/{br}", f"{cd}/logs/refs/heads/{br}"):
        allow += [base, base + ".lock"]
deny = [f"{cd}/{p}" for p in ("config", "config.worktree", "commondir", "hooks", "info",
                               "modules")]
if gd != cd:
    deny += [f"{gd}/{p}" for p in ("config.worktree", "commondir", "gitdir", "modules")]
deny += [f"{top}/.codex", f"{top}/.mcp.json"]

def merged(old, new):
    keep = [p for p in old if not (p == cd or p.startswith(cd + "/") or p in new)]
    return keep + new

fs["allowWrite"] = merged(fs.get("allowWrite", []), allow)
fs["denyWrite"] = merged(fs.get("denyWrite", []), deny)

fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="settings.local.json.")
with os.fdopen(fd, "w") as f:
    json.dump(cfg, f, indent=2)
    f.write("\n")
os.replace(tmp, path)
PY
exit 0
