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
# Denied:  shared config, hooks/, info/ and modules/ (writing a hook, including a submodule's,
#          means code that runs outside the sandbox the next time Alex runs git), and
#          config.worktree.
# The grants don't narrow anything further: in a main checkout .git sits inside the writable
# project dir, and Claude Code grants the common .git to linked-worktree sessions itself.
# Denying the whole .git and carving these out was tried on 2026-12-25 and doesn't work:
# in a linked worktree the deny wins and blocks every commit. So agents can write the rest
# of .git (other branch refs included); only the denies above hold. Don't add the common
# dir itself to denyWrite. See docs/agents/internals.md.
# Grants from earlier runs under the same common dir are replaced; other entries are kept.
# Never blocks the session: any failure exits 0.

dir=${CLAUDE_PROJECT_DIR:-$PWD}
cd "$dir" 2>/dev/null || exit 0
gd=$(git rev-parse --path-format=absolute --git-dir 2>/dev/null) || exit 0
cd_=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || exit 0
br=$(git symbolic-ref -q --short HEAD 2>/dev/null) || br=""

mkdir -p .claude 2>/dev/null || exit 0
python3 -I - "$dir/.claude/settings.local.json" "$gd" "$cd_" "$br" <<'PY' || exit 0
import json, os, sys
path, gd, cd, br = sys.argv[1:]
try:
    with open(path) as f:
        cfg = json.load(f)
except (OSError, ValueError):
    cfg = {}
fs = cfg.setdefault("sandbox", {}).setdefault("filesystem", {})

allow = [gd, f"{cd}/objects", f"{cd}/packed-refs.lock"]
if br:
    for base in (f"{cd}/refs/heads/{br}", f"{cd}/logs/refs/heads/{br}"):
        allow += [base, base + ".lock"]
deny = [f"{cd}/config", f"{cd}/hooks", f"{cd}/info", f"{cd}/modules"]
if gd != cd:
    deny += [f"{gd}/config.worktree", f"{gd}/modules"]

def merged(old, new):
    keep = [p for p in old if not (p == cd or p.startswith(cd + "/"))]
    return keep + new

fs["allowWrite"] = merged(fs.get("allowWrite", []), allow)
fs["denyWrite"] = merged(fs.get("denyWrite", []), deny)

tmp = path + ".tmp"
with open(tmp, "w") as f:
    json.dump(cfg, f, indent=2)
    f.write("\n")
os.replace(tmp, path)
PY
exit 0
