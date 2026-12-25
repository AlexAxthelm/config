#!/usr/bin/env python3
"""Keep Codex's agent permission profile in step with Workbench's projects.

Codex permission profiles take absolute paths only, and a linked worktree keeps its git
metadata in the main repo's .git, outside the workspace that Codex lets agents write. So this
script writes a managed section of $CODEX_HOME/config.toml with:

  - default_permissions = "alexaxthelm-agent" (top-level, before any table)
  - [permissions.alexaxthelm-agent]: extends :workspace. For every known repo, its common .git
    is writable, except config, hooks/, info/, modules/ and each worktree's config.worktree,
    which stay read-only (writing a hook = running code outside the sandbox). Credential paths
    are denied.
  - Network on, local servers allowed, domains copied from Claude's allowlist, enforced by
    Codex's network proxy ([features] network_proxy = true; without it the list is ignored).
  - [shell_environment_policy] set = bot git identity, no signing, no auto-maintenance.

Repos come from `bench projects`, the session cwd (when run as a hook) and the repos already
in the managed section. Run as a Codex SessionStart hook (codex/hooks.json) with --hook. It
also works by hand: `mise x python@3.12 -- python3 -I ~/.config/codex/agent-permissions.py`.

Everything outside the markers is left alone. The result is parsed with tomllib before it is
written; if anything looks wrong, the file is left as it was.
See ~/.config/docs/agents/internals.md.
"""
import json
import os
import re
import subprocess
import sys

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # never write a config we can't check
    print("agent-permissions: needs Python 3.11+ (tomllib); run it via "
          "`mise x python@3.12 -- python3 -I ...`. Config left unchanged.", file=sys.stderr)
    sys.exit(0)
from pathlib import Path

PROFILE = "alexaxthelm-agent"
BOT_NAME = "alexaxthelm-agent[bot]"
BOT_EMAIL = "372261628+alexaxthelm-agent[bot]@users.noreply.github.com"
# Fallback deny list; normally extended from Claude's settings (see claude_sandbox()).
DENY_READ = ["~/.ssh", "~/.config/gh", "~/.config/shell/exports_private.sh",
             "~/.docker/config.json", "~/.netrc", "~/.Renviron"]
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


def bench_paths():
    try:
        out = subprocess.run(["bench", "projects"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line.rsplit("\t", 1)[-1].strip() for line in out.stdout.splitlines() if "\t" in line]


def claude_sandbox():
    """Claude's settings are the single source for the network allowlist, extra writable
    paths, write-protected paths, credential paths and read carve-outs: return (domains,
    allow-write, deny-write, deny-read, allow-read)."""
    try:
        sb = json.loads(CLAUDE_SETTINGS.read_text()).get("sandbox", {})
    except (OSError, ValueError):
        return [], [], [], DENY_READ, []
    fsb = sb.get("filesystem", {})
    domains = sb.get("network", {}).get("allowedDomains", [])
    deny = list(dict.fromkeys(DENY_READ + fsb.get("denyRead", [])))
    return (domains, fsb.get("allowWrite", []), fsb.get("denyWrite", []), deny,
            fsb.get("allowRead", []))


def strip_block(text, markers):
    start, end = (re.escape(m) for m in markers)
    return re.sub(rf"\n?{start}\n.*?{end}\n?", "\n", text, flags=re.S)


def q(s):
    return json.dumps(s)  # a JSON string is a valid TOML basic string


def render_tables(repos, features=True):
    fs = {}
    for c in repos:
        fs[c] = "write"
        for sub in ("config", "hooks", "info", "modules"):
            fs[f"{c}/{sub}"] = "read"
        wt = Path(c, "worktrees")
        if wt.is_dir():
            for w in sorted(wt.iterdir()):
                # Explicit per-worktree entry: Codex's built-in read-only rule for the
                # workspace's own .git beats the repo-wide grant above.
                fs[str(w)] = "write"
                fs[f"{w}/config.worktree"] = "read"
    domains, allow_write, deny_write, deny_read, allow_read = claude_sandbox()
    for p in allow_write:  # e.g. ~/.npm for the npm cache
        fs[p] = "write"
    for p in deny_write:  # e.g. the agent helper scripts: readable, never writable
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
    hook = "--hook" in sys.argv
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    cfg = home / "config.toml"
    text = cfg.read_text() if cfg.exists() else ""

    known = re.findall(rf"^{re.escape(REPO_LINE)}(.+)$", text, flags=re.M)
    cwd = None
    if hook:
        try:
            cwd = json.load(sys.stdin).get("cwd")
        except (ValueError, AttributeError):
            cwd = None
    candidates = known + bench_paths() + ([cwd] if cwd else [])
    repos = sorted({c for p in candidates if (c := common_dir(p))})
    here = common_dir(cwd) if cwd else None

    body = strip_block(strip_block(text, TOP), TABLES).strip("\n") + "\n"
    if re.search(r"^\s*(default_permissions\s*=|\[shell_environment_policy)", body, flags=re.M):
        print(f"agent-permissions: {cfg} already sets default_permissions or "
              "shell_environment_policy outside the managed section; not changing it.", file=sys.stderr)
        return 0
    top = f'{TOP[0]}\ndefault_permissions = {q(PROFILE)}\n{TOP[1]}\n'
    # A second [features] table would break the file, so leave the user's alone.
    own_features = re.search(r"^\s*\[features\]", body, flags=re.M)
    if own_features and not re.search(r"^\s*network_proxy\s*=\s*true", body, flags=re.M):
        print(f"agent-permissions: {cfg} has its own [features] table; add network_proxy = true "
              "to it, or Codex will not enforce the network allowlist.", file=sys.stderr)
    new = top + body + "\n" + render_tables(repos, features=not own_features)

    try:
        tomllib.loads(new)
    except tomllib.TOMLDecodeError as e:
        print(f"agent-permissions: generated config does not parse ({e}); left unchanged.", file=sys.stderr)
        return 0
    if new != text:
        tmp = cfg.with_suffix(".toml.agent-tmp")
        tmp.write_text(new)
        os.replace(tmp, cfg)
    # Codex read config.toml before this hook ran, so a change that matters to this session
    # (anything but other repos' git grants) only applies after a restart.
    others = [r for r in set(repos) | set(known) if r != here]
    own = git_dir(cwd) if cwd else None
    if hook and (here and here not in known
                 or relevant(text, others, here, own) != relevant(new, others, here, own)):
        # SessionStart stdout reaches the model as context.
        print("Agent setup changed after this Codex session loaded its config (identity, "
              "sandbox or git permissions), so this session runs on the old setup. Before doing "
              "anything else, tell Alex this session needs a restart, and don't commit until "
              "`git var GIT_AUTHOR_IDENT` shows alexaxthelm-agent[bot].")
    return 0


def git_dir(path):
    try:
        out = subprocess.run(["git", "-C", path, "rev-parse", "--path-format=absolute", "--git-dir"],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def relevant(text, others, here, own):
    """The config without what doesn't affect this session: the managed repo list, other
    repos' git grants, and grants for this repo's other worktrees."""
    keep = []
    for line in text.splitlines():
        if line.startswith(REPO_LINE) or any(f'"{r}' in line for r in others):
            continue
        if here and f'"{here}/worktrees/' in line and not (own and f'"{own}"' in line
                                                           or own and f'"{own}/' in line):
            continue
        keep.append(line)
    return "\n".join(keep)


if __name__ == "__main__":
    sys.exit(main())
