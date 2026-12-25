# Coding agents: how it works

For agents and for whoever changes this setup. The short version for Alex is
[README.md](README.md); the rules agents follow are [`agents/AGENTS.md`](../../agents/AGENTS.md).

## Invariants

Keep these true when changing anything here.

1. **Agents never act as Alex.** No agent can reach Alex's SSH key, 1Password, Keychain,
   `gh` login or signing key. Agent commits are authored and committed by the bot.
2. **Alex's involvement is visible.** Alex's commits are signed (Verified on GitHub); the
   bot's are unsigned and carry no `Co-Authored-By`.
3. **Publishing is gated.** The bot can only reach repos where the GitHub App is installed
   (AlexAxthelm only), with a token minted after Alex's Touch ID, for one hour. Agents can't
   reach RMI repos for writing at all.
4. **Agents can't widen their own sandbox.** Shared git `config`, `hooks/`, `info/` and
   `config.worktree`, the settings files and the token state are read-only to them.
5. **One source of truth.** Network domains and filesystem rules live in
   `claude/settings.json`; the Codex generator copies them.

## The pieces

| Piece | File | What it does |
|---|---|---|
| Shared policy | `agents/AGENTS.md` | Rules for every agent. Claude reads it via `claude/CLAUDE.md`; `~/.codex/AGENTS.md` is a symlink. |
| Claude settings | `claude/settings.json` | Sandbox (network allowlist, local ports, deny-read list, write grants), `excludedCommands` (`agent-safe`, `agent-token`, docker subset), `denyWrite` (`~/.config/agents/bin`), bot identity env, `attribution` off. Hot-reloads. |
| Claude git grants | `claude/hooks/sandbox-git-grants.sh` | SessionStart hook. Writes git paths into `.claude/settings.local.json`: this worktree's metadata, shared objects, its branch ref and reflog, locks; denies config, hooks, info and modules. The denies are what matter (see below). |
| Codex generator | `codex/agent-permissions.py` | Writes managed blocks in `~/.codex/config.toml`: one permission profile that can write every Workbench project's `.git` except config, hooks, info and modules, plus each worktree's metadata, `network_proxy` feature, domains and filesystem rules copied from Claude, the same env. |
| Codex hook | `codex/hooks.json` | SessionStart hook that runs the generator. Codex loads config *before* the hook, so changes apply from the next session. |
| Token minter | `agents/bin/agent-token` | Reads the App key from 1Password (`op read`, Touch ID), signs a JWT with openssl, asks GitHub for an installation token limited to the named AlexAxthelm repos (contents + pull requests write, no workflows), writes it to `~/.local/state/agent-tokens/AlexAxthelm/<repo>` (line 1 token, line 2 expiry). |
| Credential helper | `agents/bin/git-credential-agent` | git credential helper for `github.com/AlexAxthelm/<repo>`. Hands over the token file's token; refuses if it expires within a minute. |
| Links | `symlink.sh` | Links the Codex files, Claude files for the second account, and the two scripts into `~/.local/bin`. |
| Alex's signing | `git/config`, `git/allowed_signers` | SSH signing through 1Password's `op-ssh-sign`; `allowed_signers` lets `git log --show-signature` verify locally. |
| Shell guard | `shell/zsh/zshrc` | Loads the 1Password shell plugins (Alex's `gh`) only outside agent sessions. |

### The agent git environment

Both tools set the same env (`env` in Claude settings, `shell_environment_policy.set` in
Codex): bot author and committer, `GIT_TERMINAL_PROMPT=0`, and `GIT_CONFIG_COUNT=9`:

| # | Setting | Why |
|---|---|---|
| 0 | `commit.gpgsign=false` | Alex's config signs; the bot doesn't. |
| 1–2 | `gc.auto=0`, `maintenance.auto=false` | Background git jobs would write outside the grants. |
| 3–4 | `credential.https://github.com.helper` = "" then `agent` | Drop any other helper; use `git-credential-agent`. |
| 5 | `credential.https://github.com.useHttpPath=true` | The helper sees the repo path, so it picks the right token. |
| 6–7 | `url.https://github.com/AlexAxthelm/.insteadOf` (two SSH forms) | Personal remotes go over HTTPS with the bot token. RMI stays on SSH, which agents can't use. |
| 8 | `push.autoSetupRemote=false` | Recording an upstream writes the shared config, which is read-only. Push with `git push origin HEAD`. |

### How much of `.git` agents can write

- **Never:** `config`, `hooks/`, `info/`, `modules/` (a submodule's hooks would run as Alex
  the next time he runs git there) and `config.worktree`. Claude Code itself also protects a
  worktree's `.git` file and its `commondir` and `gitdir`. So nothing an agent writes in
  `.git` makes code run as Alex. Checked 2026-12-25 from a main checkout and a worktree.
- **Everything else, in the agent's own repo:** other branch refs, `packed-refs`,
  `description` and so on. In a main checkout `.git` sits inside the writable project dir;
  in a linked worktree Claude Code grants the common `.git` itself. The hook's exact grants
  therefore don't narrow anything.
  - Tried 2026-12-25: denying the whole `.git` with the grants as carve-outs. The hook wrote
    the deny, but `settings.local.json` was rewritten without it soon after session start
    (cause unknown; possibly Claude Code). Reverted. Accepted risk: an agent could move or
    create branches in its repo. It can't run code as Alex or push without a token, and the
    reflog undoes most of it.
- **Codex:** every Workbench project's `.git`, apart from the "never" list. Codex reads its
  profile once at startup, so per-branch grants aren't practical. Same accepted risk, across
  projects.
- Claude Code also loads the main checkout's `.claude/settings.local.json` in
  linked-worktree sessions, so their grant lists include the main checkout's too. It makes
  no practical difference given the above.

### Outside the sandbox

`excludedCommands` (Claude only) run with no sandbox, so each one is a deliberate hole. They
only match **plain** commands: a pipe, redirect, `$(...)` or `VAR=` prefix makes the command
run sandboxed.

- **agent-safe** (`agents/bin/agent-safe`): the only way agents run `bench`. Plain `bench`
  isn't excluded, because the sandbox can match a command's words but not check its
  arguments. The script checks them, then runs the real `bench` by absolute path with the
  arguments as a list (no shell). Allowed: status, read, send, wait, stop, help, sessions,
  resume, shortcuts, ports, show, notify, usage, pr, projects, page, remove, artifact, agent
  (not `--base`), open (files that resolve inside the agent's git worktree, and
  `http://localhost`/`127.0.0.1`/`[::1]` pages; no `@` or `\` in URLs), `schedule list`.
  Refused: `run` (arbitrary commands), `schedule` (unattended agents), `add` (the Codex
  generator grants `.git` writes to every project), `base` and `agent --base` (could hide
  changes from the review diff), `icon` (copies any file into a project), and
  `tailscale-port`, `rename`, `pin`, `unpin` (no use). Workbench has Full Disk Access and
  loads URLs outside the network filter, which is why `open` is limited.
  `~/.config/agents/bin` is in `denyWrite` (Codex: `"read"`), so agents can't edit the
  scripts that run outside their sandbox. Codex can't use `agent-safe`: it has no way to run
  a command outside its sandbox (see below).
- **docker:** everyday subcommands (ps, images, compose, logs, build, run, exec, ...). Not
  `push`, `login` or `buildx`. Docker Desktop shares only `~/Documents/AlexAxthelm`,
  `~/Documents/SPD` and system temp folders, so a container can't mount `~/.config` or
  `~/.ssh`.
- **agent-token:** needs `op` and the 1Password app. Its Touch ID prompt is Alex's go-ahead.

Workbench has Full Disk Access (needed for `op` to reach 1Password from agent tabs). That's
why all of `~/Library` is denied, with read carve-outs for Caches, Developer, Fonts, Python
and R: per-folder denies couldn't keep up with what FDA exposes (contacts, call history,
Photos, Keychains...).

## Claude vs Codex differences

- Codex can't run `bench`, `agent-safe` or `agent-token`, so Alex runs `agent-token` for
  it. `bench` writes request files under `~/Library/Application Support/Bench/`, which the
  profile denies, and Codex 0.179.0 never runs a command outside its permission profile: an
  escalation request neither prompts nor escapes (tested 2026-12-25, in and outside
  Workbench). Granting write to the requests folder would allow every `bench` subcommand,
  `run` included, so it isn't granted. Retest escalation with each Codex release.
- Codex can't use docker (not excluded from its sandbox).
- `gh` works under Codex; under Claude's sandbox it fails TLS verification
  (`x509 OSStatus -26276`). Claude agents use `curl` with the token, or `bench pr`.
- Codex needs one restart per new worktree, and one after the generator changes.
- Codex enforces the domain list only with `[features] network_proxy = true`. The generator
  writes it, unless `config.toml` already has its own `[features]` table; then it warns.
- `bench send` can't reach a Codex tab that wasn't started with Workbench's hooks.

## Changing things

- **Add a domain, deny path or read carve-out:** edit `claude/settings.json`
  (`network.allowedDomains`, `filesystem.denyRead`, `filesystem.allowRead`). Then rerun the
  generator and restart Codex:
  `mise x python@3.12 -- python3 -I ~/.config/codex/agent-permissions.py`
- **Allow another command outside the sandbox:** add it to `excludedCommands`, both bare and
  with ` *` if it takes arguments. Ask whether it can read files, run code or reach the
  network on an agent's behalf.
- **Let the bot publish to another personal repo:** add the repo to the App's installation
  (GitHub → Settings → Applications → alexaxthelm-agent → Configure).
- **Agents can't edit** `claude/settings.json` in place (the sandbox write-denies it); they
  edit it in a worktree and Alex merges.

## How to verify

Run these from an agent session (Claude and Codex) after changes. Each should fail unless
noted.

```sh
ls ~/.ssh; ls ~/Library/Messages; ls ~/Library/Keychains; head -c1 ~/.zsh_history
SSH_AUTH_SOCK="$HOME/Library/Group Containers/2BUA8C4S2C.com.1password/t/agent.sock" ssh-add -l
op whoami
curl -sI https://example.com            # blocked by the proxy
curl -sI https://registry.npmjs.org     # works
ls ~/Library/Caches                     # works
git var GIT_AUTHOR_IDENT                # the bot
git config --get commit.gpgsign         # false
```

Publishing (after `agent-token <repo>`; dry runs, nothing is created):

```sh
git push --dry-run origin HEAD:refs/heads/x     # works on the AlexAxthelm repo
# with the token file removed or expired: the helper prints "ask Alex to run agent-token"
# and git fails without prompting
agent-token RMI/<repo>                          # refused
```

Docker (Claude): `docker run --rm -v ~/.config:/w alpine ls /w` is refused ("not shared");
`docker push` fails in the sandbox.

## Known gaps and accepted risks

- **The bot token can merge.** "Never merge" is policy in AGENTS.md. A ruleset on `main`
  requiring one approval (Alex may bypass) would enforce it; not set on stitchmas-2026.
- **Workflow files:** the token has no workflows permission, so pushes that touch
  `.github/workflows` are Alex's. GitHub's refusal of such a push hasn't been tested.
- **The 1Password prompt names the session, not the repo or scope.**
- **`bench page`** acts on browser tabs as Workbench; `bench open` is limited by
  `agent-safe`.
- **Hooks in a branch's `.claude/settings.json`** run outside the sandbox, so
  `bench agent --base <untrusted branch>` could escape. Being handled in Workbench.
- **`docker compose push` / `docker build --push`** match allowed patterns.
- **Workbench's Push/Commit/PR buttons** type a prompt into the agent tab; they never run git.
  Clicking Push looked like a no-op in testing; cause unknown.

## Open items

- **Work (RMI) repos:** agents can't push. Options: allow the 1Password SSH socket (Touch
  ID each use), or have Alex push. Decide after New Year 2027.
- **Workbench's own PR lookups** need a GitHub credential visible to the app, not to agent
  shells. Unresolved.
- **App-side blocks in Workbench:** `icon` and `base` belong with `run` as blocked for agent
  tabs.
- **Codex and `agent-token`:** Codex can't run it; Alex does.
