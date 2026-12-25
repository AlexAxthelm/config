# Coding agents: what they can do

How Claude Code and Codex are set up on this machine, what they can and can't do, and when
you'll be asked for Touch ID. For how it's built and how to change it, see
[internals.md](internals.md). The rules the agents themselves follow are in
[`agents/AGENTS.md`](../../agents/AGENTS.md).

## The idea in one paragraph

Agents work as **`alexaxthelm-agent[bot]`**, never as you. They commit freely in their own
worktree, inside a sandbox that can't reach your SSH key, 1Password, Keychain or personal
data. Publishing is the only thing that needs you: on your personal repos an agent pushes
and opens PRs as the bot after you approve with Touch ID; on work repos you push. Your own
commits are signed and show **Verified**; the bot's are unsigned. So GitHub shows exactly
what you did: your signed commits, and your approval or merge of the bot's PRs.

## What agents can do

| | Claude | Codex |
|---|---|---|
| **Commit** in their worktree, as the bot, no prompts | yes | yes (a new worktree's first session needs one restart) |
| **Amend or rebase** their own commits until pushed | yes | yes |
| **Read** your projects and most of your home folder | yes | yes |
| **Write** their worktree and their repo's git data (but never git hooks or config) | yes, own repo (so they could also move other branches) | yes, every Workbench project |
| Change a repo's git **config or hooks** | no | no |
| **Network**: GitHub, npm, PyPI, CRAN, Posit, r-universe, mise | yes | yes |
| Network: **anywhere else** | blocked | blocked |
| Run **local servers** (dev servers, ports) | yes | yes |
| **Docker** (compose, run, build, exec, logs...) | yes, outside the sandbox | no |
| Docker **push / login** | no | no |
| Docker **mounts** | only `~/Documents/AlexAxthelm` and `~/Documents/SPD` | n/a |
| **Workbench** (`bench`): status, messages, new agents, pages, artifacts | yes, through `agent-safe bench ...` (not `run`, `schedule`, `add`, `base` or `icon`; `open` only for its own files and local pages) | no |
| **`gh` CLI** | broken in the sandbox (certificate error); uses `curl` | works |
| **Read GitHub**: public repos, and RMI repos (read-only token) | yes | yes |
| **Push and open PRs on your personal repos** | runs `agent-token` itself, after your Touch ID | asks you to run `agent-token`, then pushes |
| Push to **work (RMI) repos** | no, tells you when a branch is ready | no |
| Change **workflow files** (`.github/workflows`) on GitHub | no, you push those | no |
| **Merge, approve, release, comment** | no (instructions; see Limits) | no |

What agents **can't read**: `~/.ssh`, 1Password, your Keychain, `~/Library` (apart from
Caches, Developer, Fonts, Python, R), the Photos library, shell history, `~/.config/gh`,
`exports_private.sh`, `~/.docker/config.json`, `~/.codex/auth.json`.

What they **can read** that's worth knowing: `GITHUB_TOKEN` in their environment is the RMI
read-only token (`ghcli-RMI-MBA`, expires 2027-12-17). It's there on purpose.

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

- **Bring in changes to this setup:** `git -C ~/.config merge --ff-only <branch>`. Claude picks
  up `claude/settings.json` by itself. For anything Codex uses, also run
  `mise x python@3.12 -- python3 -I ~/.config/codex/agent-permissions.py` and restart Codex.
- **Let an agent publish on a personal repo:** tell it to push or open a PR. A Claude agent
  runs `agent-token` and you approve Touch ID. For Codex, run `agent-token <repo>` in your
  terminal first. The token lasts an hour and covers only that repo.
- **The agent's branch changes workflow files:** push it yourself; the bot token can't.
- **Work repos:** the agent tells you when a branch is ready; you push it and open the PR.
- **Codex says it can't commit in a new worktree:** restart it once in that tab.
- **A tool fails with "Operation not permitted" under `~/Library/...`:** it needs a folder
  agents can't read; add it to `allowRead` (see internals.md).
- **A site is blocked:** add it to `allowedDomains` in `claude/settings.json`, then run the
  Codex generator.

## Limits and accepted risks

- **"Never merge" is an instruction, not a lock.** The bot token can merge (it has contents
  and pull-request write). To enforce it on a repo, add a ruleset on `main` requiring one
  approval, with yourself allowed to bypass.
- **Workbench's Commit/Push/PR buttons ask the agent;** they don't run git as you.
- **Codex can't message other agents.** It has no way to run anything outside its sandbox,
  and letting it write `bench`'s request files would also let it use `bench run`.
- **Hooks in a repo's `.claude/settings.json` run outside the sandbox.** Be careful starting
  agents on branches you didn't write.
- **Docker:** `docker compose push` and `docker build --push` aren't blocked.
- **Codex** gets network and filesystem rules from the same source as Claude, but through its
  own sandbox; it needs a restart to pick up changes.
- **Work-repo pushes by agents** aren't set up (planned for after New Year 2027).
