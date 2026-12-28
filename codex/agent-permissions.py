#!/usr/bin/env python3
"""Keep Codex's agent permission profile in step with Workbench's projects.

A linked worktree keeps its git metadata in the main repo's .git, outside the workspace that
Codex lets agents write, and Codex keeps the workspace's own .git read-only. So this script
writes a managed section of $CODEX_HOME/config.toml with:

  - default_permissions = "alexaxthelm-agent" (top-level, before any table)
  - [permissions.alexaxthelm-agent]: extends :workspace. For every known repo, only the parts
    of its .git that commits write are writable (objects, refs, logs, packed-refs, index, HEAD,
    merge/rebase state, each worktree's metadata dir). Everything else stays read-only,
    including config, config.worktree, commondir, gitdir, hooks/, info/ and modules/: through
    those an agent could make Alex's next git command run its code. Each checkout's .claude/,
    .codex/ and .mcp.json are read-only too (hooks there run outside the sandbox). Paths may
    use ~. Credential paths are denied.
  - Network on, local servers allowed, domains copied from Claude's allowlist, enforced by
    Codex's network proxy ([features] network_proxy = true; without it the list is ignored).
  - [shell_environment_policy] set = bot git identity, no signing, no auto-maintenance.

Repos come from `bench projects`, the session cwd (when run as a hook) and the repos already
in the managed section. Run as a Codex SessionStart hook (codex/hooks.json) with --hook. It
also works by hand: `mise x python@3.12 -- python3 -I ~/.config/codex/agent-permissions.py`.

Everything outside the markers is left alone. The result is parsed with tomllib before it is
written; if anything looks wrong (including Claude's settings missing or lacking the
credential denies), the file is left as it was. Concurrent runs are serialized with a lock.
See ~/.config/docs/agents/internals.md.
"""
import fcntl
import json
import os
import tempfile
import time
import re
import shutil
import subprocess
import sys

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # never write a config we can't check
    _msg = ("agent-permissions: needs Python 3.11+ (tomllib); run it via "
            "`mise x python@3.12 -- python3 -I ...`. Codex's agent profile left unchanged.")
    print(_msg, file=sys.stderr)
    if "--hook" in sys.argv:
        print(_msg + " Tell Alex before doing anything else.")
    sys.exit(0)
from pathlib import Path

PROFILE = "alexaxthelm-agent"
BOT_NAME = "alexaxthelm-agent[bot]"
BOT_EMAIL = "372261628+alexaxthelm-agent[bot]@users.noreply.github.com"
# Always denied, on top of Claude's denyRead; Claude's settings must also deny these (see
# claude_sandbox()), or the profile isn't rewritten.
DENY_READ = ["~/.ssh", "~/.config/gh", "~/.config/shell/exports_private.sh",
             "~/.docker/config.json", "~/.netrc", "~/.Renviron"]
REQUIRED_DENY = ["~/.ssh", "~/Library", "~/.codex/auth.json"]
# Files a commit, merge, rebase or cherry-pick writes directly in a checkout's git dir.
GIT_STATE = ["index", "index.lock", "HEAD", "HEAD.lock", "ORIG_HEAD", "ORIG_HEAD.lock",
             "FETCH_HEAD", "COMMIT_EDITMSG", "MERGE_HEAD", "MERGE_MSG", "MERGE_MODE",
             "AUTO_MERGE", "AUTO_MERGE.lock", "REBASE_HEAD", "REBASE_HEAD.lock", "CHERRY_PICK_HEAD",
             "CHERRY_PICK_HEAD.lock", "REVERT_HEAD", "REVERT_HEAD.lock", "SQUASH_MSG",
             "MERGE_AUTOSTASH", "MERGE_AUTOSTASH.lock", "logs/HEAD", "logs/HEAD.lock", "rebase-merge",
             "rebase-apply", "sequencer", "shallow", "shallow.lock"]
# Not rr-cache: with rerere.enabled unset, git turns rerere on when rr-cache exists, so an
# agent could plant resolutions git would reuse in Alex's next merge.
# Not grantable by name, so they fail in a main checkout (linked worktrees are fine): the
# per-process temp files of git stash (index.stash.<pid>) and git commit <paths>
# (next-index-<pid>.lock). See internals.md.
GIT_SHARED = ["objects", "refs", "logs/refs", "packed-refs", "packed-refs.lock"]
GIT_READ_ONLY = ["config", "config.worktree", "commondir", "gitdir", "hooks", "info", "modules"]
CHECKOUT_READ_ONLY = [".claude", ".codex", ".mcp.json"]


class SettingsError(Exception):
    pass
CLAUDE_SETTINGS = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".config" / "claude"),
                       "settings.json")
ENV = {
    "GIT_AUTHOR_NAME": BOT_NAME, "GIT_AUTHOR_EMAIL": BOT_EMAIL,
    "GIT_COMMITTER_NAME": BOT_NAME, "GIT_COMMITTER_EMAIL": BOT_EMAIL,
    "GIT_CONFIG_COUNT": "9",
    "GIT_CONFIG_KEY_0": "commit.gpgsign", "GIT_CONFIG_VALUE_0": "false",
    "GIT_CONFIG_KEY_1": "gc.auto", "GIT_CONFIG_VALUE_1": "0",
    "GIT_CONFIG_KEY_2": "maintenance.auto", "GIT_CONFIG_VALUE_2": "false",
    # Publishing (Phase 3): only git-credential-agent answers for github.com, with the bot
    # token from agent-token; Alex's repos go over HTTPS, everything else stays on SSH,
    # which agents can't use.
    "GIT_CONFIG_KEY_3": "credential.https://github.com.helper", "GIT_CONFIG_VALUE_3": "",
    "GIT_CONFIG_KEY_4": "credential.https://github.com.helper", "GIT_CONFIG_VALUE_4": "agent",
    "GIT_CONFIG_KEY_5": "credential.https://github.com.useHttpPath", "GIT_CONFIG_VALUE_5": "true",
    "GIT_CONFIG_KEY_6": "url.https://github.com/AlexAxthelm/.insteadOf", "GIT_CONFIG_VALUE_6": "git@github.com:AlexAxthelm/",
    "GIT_CONFIG_KEY_7": "url.https://github.com/AlexAxthelm/.insteadOf", "GIT_CONFIG_VALUE_7": "ssh://git@github.com/AlexAxthelm/",
    # .git/config is read-only for agents, so git can't record an upstream after a push.
    "GIT_CONFIG_KEY_8": "push.autoSetupRemote", "GIT_CONFIG_VALUE_8": "false",
    "GIT_TERMINAL_PROMPT": "0",
    # Agents get their own npm cache: a writable ~/.npm would let them plant packages that
    # run the next time Alex uses npx. npm expands the ~.
    "npm_config_cache": "~/.cache/agent-npm",
}
TOP = ("# >>> alexaxthelm-agent top (managed by ~/.config/codex/agent-permissions.py) >>>",
       "# <<< alexaxthelm-agent top <<<")
TABLES = ("# >>> alexaxthelm-agent tables (managed by ~/.config/codex/agent-permissions.py) >>>",
          "# <<< alexaxthelm-agent tables <<<")
REPO_LINE = "# repo: "


def common_dir(path):
    try:
        out = subprocess.run(
            ["git", "-C", path, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    d = out.stdout.strip()
    return d if out.returncode == 0 and d.endswith(".git") and os.path.isdir(d) else None


BENCH = "/Applications/Workbench.app/Contents/Resources/bench-cli/bench"


def bench_paths():
    # Workbench puts bench on PATH only in its own terminals; a manual run elsewhere needs
    # the full path, or new projects are silently left out.
    exe = shutil.which("bench") or BENCH
    try:
        out = subprocess.run([exe, "projects"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        print("agent-permissions: couldn't ask Workbench for its projects; only repos already "
              "known (and this session's) are included.", file=sys.stderr)
        return []
    return [line.rsplit("\t", 1)[-1].strip() for line in out.stdout.splitlines() if "\t" in line]


def claude_sandbox():
    """Claude's settings are the single source for the network allowlist, extra writable
    paths, write-protected paths, credential paths and read carve-outs: return (domains,
    allow-write, deny-write, deny-read, allow-read)."""
    try:
        sb = json.loads(CLAUDE_SETTINGS.read_text()).get("sandbox", {})
    except (OSError, ValueError) as e:
        raise SettingsError(f"can't read {CLAUDE_SETTINGS} ({e})")
    fsb = sb.get("filesystem", {})
    domains = sb.get("network", {}).get("allowedDomains", [])
    missing = [p for p in REQUIRED_DENY if p not in fsb.get("denyRead", [])]
    if missing or not domains:
        raise SettingsError(f"{CLAUDE_SETTINGS} lacks " + (
            f"denyRead entries {missing}" if missing else "network.allowedDomains"))
    deny = list(dict.fromkeys(DENY_READ + fsb.get("denyRead", [])))
    return (domains, fsb.get("allowWrite", []), fsb.get("denyWrite", []), deny,
            fsb.get("allowRead", []))


def strip_block(text, markers):
    start, end = (re.escape(m) for m in markers)
    return re.sub(rf"\n?{start}\n.*?{end}\n?", "\n", text, flags=re.S)


def q(s):
    # A JSON string is a valid TOML basic string, as long as non-ASCII characters stay
    # literal: TOML has no surrogate-pair escapes, so "\\ud83e\\uddea" would not parse.
    return json.dumps(s, ensure_ascii=False)


def render_tables(repos, features=True):
    fs = {}
    for c in repos:
        # Grant only what commits write; the rest of .git stays read-only (a new worktree's
        # metadata included, until its own session regenerates this).
        for sub in GIT_SHARED + GIT_STATE:
            fs[f"{c}/{sub}"] = "write"
        for sub in GIT_READ_ONLY:
            fs[f"{c}/{sub}"] = "read"
        checkouts = [Path(c).parent]
        wt = Path(c, "worktrees")
        if wt.is_dir():
            for w in sorted(p for p in wt.iterdir() if p.is_dir()):
                # Explicit per-worktree entry: Codex's built-in read-only rule for the
                # workspace's own .git beats a broader grant.
                fs[str(w)] = "write"
                for sub in GIT_READ_ONLY:
                    fs[f"{w}/{sub}"] = "read"
                try:  # gitdir holds <checkout>/.git
                    checkouts.append(Path((w / "gitdir").read_text().strip()).parent)
                except OSError:
                    pass
        for co in checkouts:
            for sub in CHECKOUT_READ_ONLY:
                fs[f"{co}/{sub}"] = "read"
    domains, allow_write, deny_write, deny_read, allow_read = claude_sandbox()
    for p in allow_write:  # e.g. the agents' npm cache
        fs[p] = "write"
    # e.g. all of ~/.config (the live dotfiles): readable, never writable. Git grants under
    # it are more specific, so they still apply.
    for p in deny_write:
        fs[p] = "read"
    for p in deny_read:
        fs[p] = "deny"
    for p in allow_read:  # carve-outs inside a denied folder; the more specific path wins
        fs[p] = "read"
    lines = [TABLES[0]]
    lines += [REPO_LINE + c for c in repos]
    lines += [f"[permissions.{q(PROFILE)}]", 'extends = ":workspace"', "",
              f"[permissions.{q(PROFILE)}.filesystem]"]
    lines += [f"{q(k)} = {q(v)}" for k, v in fs.items()]
    # Network: on, local servers allowed, domains copied from Claude's allowlist. The list is
    # only enforced with the network proxy feature on (tested 2026-12-22).
    lines += ["", f"[permissions.{q(PROFILE)}.network]", "enabled = true", "allow_local_binding = true"]
    if domains:
        lines += ["", f"[permissions.{q(PROFILE)}.network.domains]"]
        lines += [f"{q(d)} = \"allow\"" for d in domains]
    if features:
        lines += ["", "[features]", "network_proxy = true"]
    lines += ["", "[shell_environment_policy.set]"]
    lines += [f"{k} = {q(v)}" for k, v in ENV.items()]
    lines.append(TABLES[1])
    return "\n".join(lines) + "\n"


def main():
    # Before the lock and any slow step: the load window is measured from here.
    global HOOK_START
    HOOK_START = time.time()
    hook = "--hook" in sys.argv
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    cfg = home / "config.toml"
    home.mkdir(parents=True, exist_ok=True)
    # Parallel session starts would otherwise race on read-modify-write.
    with open(home / "config.toml.agent-lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            return update(cfg, hook)
        except SettingsError as e:
            msg = f"agent-permissions: {e}; Codex's agent profile left unchanged."
            print(msg, file=sys.stderr)
            if hook:
                print(msg + " Tell Alex before doing anything else.")
            return 0


def update(cfg, hook):
    text = cfg.read_text() if cfg.exists() else ""

    known = re.findall(rf"^{re.escape(REPO_LINE)}(.+)$", text, flags=re.M)
    cwd = None
    payload = {}
    if hook:
        try:
            payload = json.load(sys.stdin)
            cwd = payload.get("cwd")
        except (ValueError, AttributeError):
            payload, cwd = {}, None
    candidates = known + bench_paths() + ([cwd] if cwd else [])
    repos = sorted({c for p in candidates if (c := common_dir(p))})
    here = common_dir(cwd) if cwd else None

    body = strip_block(strip_block(text, TOP), TABLES).strip("\n") + "\n"
    # Each of these leaves the session on the old setup, so they're reported to the agent
    # (SettingsError), not just printed.
    try:
        user = tomllib.loads(body)
    except tomllib.TOMLDecodeError as e:
        raise SettingsError(f"{cfg} does not parse outside the managed section ({e})")
    if "default_permissions" in user or "shell_environment_policy" in user:
        raise SettingsError(f"{cfg} already sets default_permissions or "
                            "shell_environment_policy outside the managed section")
    top = f'{TOP[0]}\ndefault_permissions = {q(PROFILE)}\n{TOP[1]}\n'
    # A second [features] table would break the file, so leave the user's alone.
    own_features = "features" in user
    if own_features and (not isinstance(user["features"], dict)
                         or user["features"].get("network_proxy") is not True):
        raise SettingsError(f"{cfg} has its own [features] table without network_proxy = true, "
                            "so Codex wouldn't enforce the network allowlist")
    new = top + body + "\n" + render_tables(repos, features=not own_features)

    try:
        tomllib.loads(new)
    except tomllib.TOMLDecodeError as e:
        raise SettingsError(f"the generated config does not parse ({e})")
    # Before writing: this run's own write must not count as a version Codex loaded.
    loaded = loaded_versions(cfg, text) if hook else []
    if new != text:
        fd, tmp = tempfile.mkstemp(dir=cfg.parent, prefix="config.toml.agent-")
        with os.fdopen(fd, "w") as f:
            f.write(new)
        if text and not in_history(cfg, text):
            # Keep the version being replaced (dated by its mtime): a session that loaded it
            # may run its hook after this one.
            save_snapshot(cfg, text, ts=cfg.stat().st_mtime)
        os.replace(tmp, cfg)
        save_snapshot(cfg, new)
    # Codex read config.toml before this hook ran, so a change that matters to this session
    # (anything but other repos' git grants) only applies after a restart. Compare with the
    # version this session loaded, not the file as it is now: another session's hook may have
    # rewritten it in between.
    if not hook:
        return 0
    others = [r for r in set(repos) | set(known) if r != here]
    own = git_dir(cwd) if cwd else None
    top = toplevel(cwd) if cwd else None
    want = relevant(new, others, here, own, top)
    stale = False
    for old in loaded:
        old_known = re.findall(rf"^{re.escape(REPO_LINE)}(.+)$", old or "", flags=re.M)
        if old is None or (here and here not in old_known) \
                or relevant(old, others, here, own, top) != want:
            stale = True
    active = session_profile(payload.get("transcript_path") if isinstance(payload, dict) else None)
    if active and active != PROFILE:
        # A resumed conversation keeps the permission profile it started with (seen
        # 2026-12-28: a conversation from before this profile existed still ran ":workspace").
        print(f"This Codex conversation runs with the permission profile {active!r}, not "
              f"{PROFILE!r}: resumed conversations keep the profile they started with, so it "
              "lacks the agent sandbox rules. Before doing anything else, tell Alex this tab "
              "needs a fresh conversation (not a resumed one), and don't commit or run other "
              "commands until then.")
        return 0
    if stale:
        # SessionStart stdout reaches the model as context.
        print("Agent setup changed after this Codex session loaded its config (identity, "
              "sandbox or git permissions), so this session runs on the old setup. Before doing "
              "anything else, tell Alex this session needs a restart, and don't commit until "
              "`git var GIT_AUTHOR_IDENT` shows alexaxthelm-agent[bot].")
    return 0


HISTORY_KEEP = 50


def history_dir(cfg):
    return cfg.parent / "config.toml.agent-history"


def history(cfg):
    """(time, path) of each saved version; files with other names are ignored."""
    out = []
    try:
        for p in history_dir(cfg).glob("*.toml"):
            if p.stem.isdigit():
                out.append((int(p.stem) / 1e9, p))
    except OSError:
        pass
    return sorted(out)


def in_history(cfg, text):
    h = history(cfg)
    try:
        return bool(h) and h[-1][1].read_text() == text
    except OSError:
        return False


def save_snapshot(cfg, text, ts=None):
    """Keep each version this script writes (and the one it replaces), named by time, so a
    later hook can tell which version a session loaded."""
    d = history_dir(cfg)
    d.mkdir(mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    ns = int(ts * 1e9) if ts is not None else time.time_ns()
    os.replace(tmp, d / f"{ns}.toml")
    for _, old in history(cfg)[:-HISTORY_KEEP]:
        old.unlink(missing_ok=True)


# Codex loads config.toml just before it runs SessionStart hooks. Versions written within
# this many seconds before the hook may postdate what the session loaded, so the hook checks
# them too. (Process start times don't work: Codex can host sessions in a long-running
# app-server daemon.)
LOAD_WINDOW = 15
HOOK_START = time.time()  # reset at the top of main()


def loaded_versions(cfg, current):
    """The config versions this Codex session may have loaded at startup: the newest one
    written before the load window, and any written during it. None stands for a version
    that can't be known: then the session is told to restart."""
    start = HOOK_START - LOAD_WINDOW
    versions = history(cfg)
    if cfg.exists():
        versions.append((cfg.stat().st_mtime, cfg))
    before = [v for v in versions if v[0] < start]
    unsure = [v for v in versions if v[0] >= start]
    picks = ([max(before, key=lambda v: v[0])] if before else []) + unsure
    out = [] if before else [None]
    for _, p in picks:
        try:
            out.append(p.read_text())
        except OSError:
            out.append(None)
    return out or [None]


def session_profile(transcript):
    """The permission profile id the conversation last ran with, from its transcript, or
    None for a new conversation or one that can't be read."""
    if not transcript:
        return None
    # Read backwards in chunks until a turn_context turns up: it's usually near the end, but
    # a fixed cutoff could miss it behind a large output and let an old profile through.
    chunk = 4 << 20
    try:
        with open(transcript, "rb") as f:
            pos = f.seek(0, os.SEEK_END)
            tail = b""
            while pos > 0:
                step = min(chunk, pos)
                pos -= step
                f.seek(pos)
                buf = f.read(step) + tail
                lines = buf.split(b"\n")
                tail = lines.pop(0) if pos > 0 else b""  # may be a partial line
                for line in reversed(lines):
                    if (prof := turn_profile(line)) is not None:
                        return prof
    except OSError:
        return None
    return None


def turn_profile(line):
    """For a turn_context record, its permission profile id ("" if it has none); else None."""
    if b'"turn_context"' not in line:
        return None
    try:
        o = json.loads(line)
    except ValueError:
        return None
    if not isinstance(o, dict) or o.get("type") != "turn_context":
        return None
    prof = (o.get("payload") or {}).get("active_permission_profile") or {}
    return prof.get("id") or ""


def git_dir(path):
    try:
        out = subprocess.run(["git", "-C", path, "rev-parse", "--path-format=absolute", "--git-dir"],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def toplevel(path):
    try:
        out = subprocess.run(["git", "-C", path, "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def relevant(text, others, here, own, top):
    """The config without what doesn't affect this session: the managed repo list, other
    repos' git grants, grants for this repo's other worktrees, and other checkouts'
    read-only .claude/.codex/.mcp.json entries."""
    keep = []
    for line in text.splitlines():
        if line.startswith(REPO_LINE) or any(f'"{r}' in line for r in others):
            continue
        if any(line.endswith(f'/{sub}" = "read"') for sub in CHECKOUT_READ_ONLY) and not (
                top and line.startswith(f'"{top}/')):
            continue
        # In a main checkout own == here, so no worktree line is this session's.
        mine = own and own != here and (f'"{own}"' in line or f'"{own}/' in line)
        if here and f'"{here}/worktrees/' in line and not mine:
            continue
        keep.append(line)
    return "\n".join(keep)


if __name__ == "__main__":
    sys.exit(main())
