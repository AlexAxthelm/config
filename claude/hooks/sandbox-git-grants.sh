#!/bin/sh
# Claude Code SessionStart hook: let the sandboxed agent commit in THIS worktree only.
#
# A linked worktree keeps its git metadata in the main repo's .git, outside the sandbox's
# writable project dir, so the default sandbox blocks commits. This writes exact grants for
# the current worktree and branch into the project's .claude/settings.local.json (globally
# gitignored). Claude Code picks the file up in the same session; tested 2026-12-21
# (docs/agents/internals.md).
#
# Model:   deny the whole common .git, then carve out (allowWrite inside denyWrite):
# Granted: shared objects, this branch's ref/reflog (+ locks), packed-refs.lock (git commit
#          takes it), and the checkout's own state: a linked worktree's metadata dir, or in a
#          main checkout only the files commit, merge and rebase write (index, HEAD, logs/HEAD,
#          rebase/merge state), never the whole .git.
# Denied:  shared config, hooks/, info/ and modules/ (writing a hook, including a submodule's,
#          means code that runs outside the sandbox the next time Alex runs git), and
#          config.worktree.
# Grants follow the branch checked out when the session starts. Claude Code also loads the
# main checkout's settings.local.json in linked-worktree sessions, so those sessions get the
# main checkout's grants too (its branch ref, index and HEAD); see docs/agents/internals.md.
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

# Files a commit, merge, rebase or cherry-pick writes in the checkout's own git dir.
STATE = ["index", "index.lock", "HEAD", "HEAD.lock", "ORIG_HEAD", "ORIG_HEAD.lock",
         "FETCH_HEAD", "COMMIT_EDITMSG", "MERGE_HEAD", "MERGE_MSG", "MERGE_MODE",
         "AUTO_MERGE", "AUTO_MERGE.lock", "REBASE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD",
         "SQUASH_MSG", "logs/HEAD", "logs/HEAD.lock", "rebase-merge", "rebase-apply",
         "sequencer"]
own = [gd] if gd != cd else [f"{gd}/{f}" for f in STATE]
allow = own + [f"{cd}/objects", f"{cd}/packed-refs.lock"]
if br:
    for base in (f"{cd}/refs/heads/{br}", f"{cd}/logs/refs/heads/{br}"):
        allow += [base, base + ".lock"]
# Deny the whole common dir first: in a main checkout it sits inside the writable project
# dir, and Claude Code adds it to linked-worktree sessions by itself, so the grants above
# only narrow anything as carve-outs inside this deny. The specific denies stay as a
# backstop inside the carve-outs.
deny = [cd, f"{cd}/config", f"{cd}/hooks", f"{cd}/info", f"{cd}/modules"]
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
