# Coding agents: what they can do

How Claude Code and Codex are set up on this machine, what they can and can't do, and when
you'll be asked for Touch ID. For how it's built and how to change it, see
[internals.md](internals.md). The rules the agents themselves follow are in
[`agents/AGENTS.md`](../../agents/AGENTS.md).

## The idea in one paragraph

Agents work as **`alexaxthelm-agent[bot]`**, never as you. They commit freely in their own
worktree. Their shell commands run in a sandbox that can't reach your SSH key, 1Password,
Keychain or personal data. Publishing is the only thing that needs you: on your personal repos an agent pushes
and opens PRs as the bot after you approve with Touch ID; on work repos you push. Your own
commits are signed and show **Verified**; the bot's are unsigned. So GitHub shows exactly
what you did: your signed commits, and your approval or merge of the bot's PRs.

## What agents can do

| | Claude | Codex |
|---|---|---|
| **Commit** in their worktree, as the bot, no prompts | yes | yes (a new worktree's first session needs one restart) |
| **Amend or rebase** their own commits until pushed | yes | yes |
| **Read** your projects and most of your home folder | yes | yes |
| **Write** their worktree and their repo's git data (never git hooks, config or `commondir`, nor the checkout's `.codex/` or `.mcp.json`) | yes, own repo (so they could also move other branches) | only what commits write, in every Workbench project; never `.claude/` either |
| Change a repo's git **config or hooks** | no | no |
| Edit your **live config** (anything in `~/.config`) | no, read only, even in a tab opened on `~/.config` (they edit a worktree) | no, read only |
| **Network**: GitHub, npm, PyPI, CRAN, Posit, r-universe, mise | yes | yes |
| **npm** installs and `npx` | yes, with their own cache (`~/.cache/agent-npm`); your `~/.npm` is read-only to them | same |
| Network: **anywhere else**, from shell commands | blocked | blocked |
| Run **local servers** (dev servers, ports) | yes | yes |
| **Docker** (compose, run, build, exec, logs...) | yes, outside the sandbox (accepted risk, see Limits) | no |
| Docker **push / login** | no | no |
| Docker **mounts** | only `~/Documents/AlexAxthelm`, `~/Documents/SPD` and system temp folders | n/a |
| **Workbench** (`bench`): status, messages, new agents, pages, artifacts | yes, through `agent-safe bench ...` (not `run`, `schedule`, `add`, `base`, `icon`, `page go`, or `agent` with `--base`, `--from`, `--pr`, `--branch` or `--linear`; `open` only for local pages, diffs and reviews, never files) | no |
| **`gh` CLI** | broken in the sandbox (certificate error); uses `curl` | works |
| **Read GitHub**: public repos, and RMI repos (read-only token) | yes | yes |
| **Push and open PRs on your personal repos** | runs `agent-token` itself, after your Touch ID | asks you to run `agent-token`, then pushes |
| Push to **work (RMI) repos** | no, tells you when a branch is ready | no |
| Change **workflow files** (`.github/workflows`) on GitHub | no, GitHub refuses the push; you push those | no |
| **Comment on PRs** you asked for on personal repos (review replies, e.g. to Copilot) | yes, with the bot token | same |
| **Merge, approve, release**, comment on issues or others' PRs | told not to, but the token could (see Limits) | same |

Commands outside the sandbox (Docker, `agent-safe`, `agent-token`) only skip it when typed
plainly: with a pipe, redirect, `$(...)` or `VAR=value` in front they run sandboxed and fail.

What agents' shell commands **can't read**: `~/.ssh`, 1Password, your Keychain, `~/Library`
(apart from Caches, Developer, Fonts, Python, R), the Photos library, shell history,
Claude's state files (`.claude.json` and its backups: `~/`, `~/.config/claude/`,
`~/.claude-personal-2/`), `~/.config/gh`, `exports_private.sh`, `~/.docker/config.json`,
`~/.codex/auth.json` and the personal Codex profile's `auth.json`, `~/.netrc`, `~/.Renviron` and
`~/.config/R/Renviron`, and the AWS, Google Cloud, Azure, Okta,
Vault, Terraform and GnuPG credential folders, and the 1Password CLI's `~/.config/op`.

**The sandbox covers shell commands only.** Web fetches and searches, MCP servers (Atlassian,
Microsoft 365), the browser and computer-use tools aren't limited by it; neither are Docker
and the other commands that run outside it. Pages Workbench shows (a `localhost` dev server,
an artifact) run their JavaScript inside Workbench, so they can reach any site too.

What they **can read** that's worth knowing: `GITHUB_TOKEN` in their environment is the RMI
read-only token (`ghcli-RMI-MBA`, all RMI repos, expires 2027-12-17). It's there on purpose,
so agents can read work repos. Their reads show up as you in GitHub's logs (not on PRs or
commits), and any agent could copy it, so keep it read-only and short-lived. It comes from
`~/.config/shell/exports_private.sh`; rotate it there.

## When 1Password asks for Touch ID

1Password is set to ask **every time** a key is used ("Ask approval for each new: request").

| You'll be asked when... | Prompt says | How often |
|---|---|---|
| **You** push, pull or fetch over SSH, or run `ssh` | 1Password wants to use your SSH key | every time |
| **You** make a commit (it gets signed): commit, amend, merge commit, each commit a rebase rewrites | 1Password wants to use your SSH key | every commit |
| **You** run `gh` in your terminal | your terminal wants CLI access | first use in a terminal, then again after ~10 minutes idle |
| **A Claude agent** runs `agent-token` to publish | *Allow bench-session-xxxx to get CLI access* | each run |
| **You** run `agent-token` (for a Codex agent, say) | your terminal wants CLI access | each run |

You're **never** asked for: agent commits, agent pushes within the hour after a token, agent
builds, tests or servers, or anything Codex does.

**The prompt doesn't say which repo or what for.** An agent prompt only means "an agent wants
a publishing token". If one appears when you haven't just asked an agent to publish, deny it.

## Everyday tasks

- **Bring in changes to this setup:** `git -C ~/.config merge --ff-only <branch>`.
  (`~/.config` is a worktree of `~/Documents/AlexAxthelm/config`, the Workbench project;
  that folder holds the git data and is otherwise unused.) Claude picks
  up `claude/settings.json` by itself. For anything Codex uses, also run
  `mise x python@3.12 -- python3 -I ~/.config/codex/agent-permissions.py` and restart Codex.
- **Let an agent publish on a personal repo:** tell it to push or open a PR. A Claude agent
  runs `agent-token` and you approve Touch ID. For Codex, run `agent-token <repo>` in your
  terminal first. The token lasts an hour and covers only that repo.
- **The agent's branch changes workflow files:** push it yourself; the bot token can't.
- **Work repos:** the agent tells you when a branch is ready; you push it and open the PR.
- **Codex says it can't commit in a new worktree:** restart it once in that tab.
- **A session needs a restart after setup changes.** A session started before a change keeps
  the old setup (one Codex session was still committing as you, with signing on). Agents now
  check `git var GIT_AUTHOR_IDENT` before their first commit and tell you if they need a
  restart. Codex also says so at startup when its setup script had to change the config.
  Restarting a Workbench tab can resume the old conversation, old notices included: if a
  restarted Codex tab keeps saying it needs a restart, close it and start a fresh one. Wait
  15 seconds after running the generator before restarting, or you'll get one needless
  notice.
- **A tool fails with "Operation not permitted":** first find out whether it was reading,
  writing or connecting to a socket. Only a failed *read* of a tool folder (like
  `~/Library/Caches`) is fixed by an `allowRead` carve-out. A write or socket failure means
  the tool needs something agents deliberately don't get (like `bench`'s request folder):
  stop and decide, don't widen `~/Library`.
- **A site is blocked:** add it to `allowedDomains` in `claude/settings.json`, then run the
  Codex generator.

## Setting up a new machine

After [MIGRATION.md](../../MIGRATION.md) §B has the repo cloned, `~/.config` added as a
worktree, `symlink.sh` run, and the Brewfile installed (it brings `mise`,
`1password-cli`, `codex`, `jq`, `gh` and Docker Desktop):

1. **1Password app** (Settings → Developer): turn on *Use the SSH agent* and *Integrate with
   1Password CLI*; set SSH key approval to *Ask approval for each new: request*. Your SSH and
   signing key (`git/config`'s `signingkey`) and the Secure Note *alexaxthelm-agent App key*
   (Personal vault; `agent-token` reads it) arrive with the vault. Then `op plugin init gh`
   for your own `gh` (the shell loads plugins only outside agent sessions).
2. **Workbench:** install it, give it **Full Disk Access** (agent tabs need it for `op`), and
   add the projects, including `~/Documents/AlexAxthelm/config` (not `~/.config`). If you set
   up a second Claude account in Workbench (`~/.claude-personal-2`), rerun
   `~/.config/symlink.sh` so it shares the settings.
3. **Claude Code:** install it (native installer, `~/.local/bin/claude`). `shell/exports.sh`
   sets `CLAUDE_CONFIG_DIR=~/.config/claude`, so start it from a new shell or Workbench.
   Nothing else: settings, hooks and instructions come from the repo.
4. **Codex:** `codex login`, then write the agent profile:
   `mise x python@3.12 -- python3 -I ~/.config/codex/agent-permissions.py`
   (`symlink.sh` already linked `~/.codex/AGENTS.md` and `~/.codex/hooks.json`). If Codex
   asks whether to trust the hook, allow it. Start conversations fresh: one created before
   the profile existed keeps Codex's stock profile when resumed (the hook warns about it).
5. **Docker Desktop** (Settings → Resources → File sharing): share only
   `~/Documents/AlexAxthelm`, `~/Documents/SPD` and the default temp folders, so containers
   can't mount `~/.config` or `~/.ssh`.
6. **GitHub:** nothing per machine. The App is installed on your account; the RMI read token
   (`GITHUB_TOKEN`) goes in `shell/exports_private.sh` (MIGRATION.md §B).
7. **Check:** from a new Claude tab and a new Codex tab, run the commands in
   [internals.md](internals.md#how-to-verify). Also check that writing anywhere under
   `~/.config` is refused, and that a test commit and reset in a worktree work.

## Limits and accepted risks

- **"Never merge" is an instruction, not a lock.** The bot token can merge: on PR #3 in
  stitchmas-2026 (at your request) it merged through the API, even though the PR changed
  workflow files, which GitHub checks only on push. You decided against a required-review
  ruleset for now (2026-12-25). To enforce it on a repo later: a ruleset on `main` requiring
  one approval, with yourself allowed to bypass.
- **While a token is live, any agent can use it.** The token file is readable by every
  agent, Claude or Codex, in any project, for its hour, so another agent could push to that
  repo too. And Pull requests: write also lets the bot approve PRs and comment anywhere,
  which agents are only told not to do.
- **Bot PRs can skip workflows.** Workflows that skip bot-authored PRs (a common guard against
  Dependabot) skip agent PRs too. stitchmas-2026 allow-lists `alexaxthelm-agent[bot]` in
  `build-and-publish.yml`; other repos may need the same.
- **Workbench's Commit/Push/PR buttons ask the agent;** they don't run git as you.
- **Codex can't message other agents.** It has no way to run anything outside its sandbox,
  and letting it write `bench`'s request files would also let it use `bench run`.
- **An agent can make the next agent run its code.** Hooks in a repo's
  `.claude/settings.json` (and `.codex/`, `.mcp.json`) run outside the sandbox when a session
  starts, and agents can move branches, `main` included, without touching files. New agents
  start from local `main`, so an agent could plant hooks there for the next one. `agent-safe`
  stops agents choosing a start point, but not this, and the startup scripts can't either
  (a planted hook runs alongside them, not after). You accepted this for now (2026-12-28);
  the fix would be Workbench starting agents from a commit you vetted. Meanwhile: if an
  agent touched branches, check `git log main` before starting new agents in that repo.
- **A rebase in progress you didn't start** could run an agent's command when you continue
  it: `git rebase --abort` instead.
- **Docker is a way around the sandbox, accepted for now (2026-12-25).** A container can mount
  your repos (Docker shares `~/Documents/AlexAxthelm` and `~/Documents/SPD`) and write their
  `.git/hooks`, which would then run as you. `docker cp` and `docker build` read files on
  your Mac before anything reaches a container, so they could copy out protected files.
  `docker compose push` and `docker build --push` aren't blocked either. Options if you
  revisit: sandbox Docker for Claude, or keep only `ps`, `images`, `logs`, `version`, `info`.
- **Codex** gets network and filesystem rules from the same source as Claude, but through its
  own sandbox; it needs a restart to pick up changes.
- **Work-repo pushes by agents** aren't set up (planned for after New Year 2027).
