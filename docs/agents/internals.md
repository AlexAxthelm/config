# Coding agents: how it works

For agents and for whoever changes this setup. The short version for Alex is
[README.md](README.md); the rules agents follow are [`agents/AGENTS.md`](../../agents/AGENTS.md).

## Invariants

Keep these true when changing anything here.

1. **Agents never act as Alex.** No sandboxed command can reach Alex's SSH key, 1Password,
   Keychain, `gh` login or signing key. Agent commits are authored and committed by the bot.
   The sandbox covers shell commands only; the channels outside it are listed under
   "Outside the sandbox", and Docker is a known exception.
2. **Alex's involvement is visible.** Alex's commits are signed (Verified on GitHub); the
   bot's are unsigned and carry no `Co-Authored-By`.
3. **Publishing is gated.** The bot can only reach repos where the GitHub App is installed
   (AlexAxthelm only), with a token minted after Alex's Touch ID, for one hour. Agents can't
   reach RMI repos for writing at all.
4. **Agents can't widen their own sandbox.** The parts of `.git` that make git run code or
   read config (`config`, `config.worktree`, `commondir`, `gitdir`, `hooks/`, `info/`,
   `modules/`), the scripts in `agents/bin`, the token state and the checkout's agent
   config (`.claude/` and `.codex/`, protected for both tools; `.mcp.json` too) are read-only
   to them. Two exceptions:
   Docker (see "Outside the sandbox"), and Codex opened on the main `~/.config` checkout,
   which could edit `claude/settings.json` and the generator (they take effect from its next
   session). Don't open Codex on the main `~/.config` checkout; use a worktree.
5. **One source of truth.** Network domains and filesystem rules live in
   `claude/settings.json`; the Codex generator copies them.

## The pieces

| Piece | File | What it does |
|---|---|---|
| Shared policy | `agents/AGENTS.md` | Rules for every agent. Claude reads it via `claude/CLAUDE.md`; `~/.codex/AGENTS.md` is a symlink. |
| Claude settings | `claude/settings.json` | Sandbox (network allowlist, local ports, deny-read list, write grants), `excludedCommands` (`agent-safe`, `agent-token`, docker subset), `denyWrite` (`~/.config/agents/bin`), bot identity env, `attribution` off. Hot-reloads. |
| Claude git grants | `claude/hooks/sandbox-git-grants.sh` | SessionStart hook. Writes git paths into `.claude/settings.local.json`: this worktree's metadata, shared objects, its branch ref and reflog, locks; denies config, hooks, info and modules. The denies are what matter (see below). |
| Codex generator | `codex/agent-permissions.py` | Writes managed blocks in `~/.codex/config.toml`: one permission profile that, for every Workbench project, can write only what commits write (objects, refs, logs, packed-refs, index, HEAD, merge/rebase state, each worktree's metadata dir) and keeps the rest of `.git` and each checkout's `.claude/`, `.codex/` and `.mcp.json` read-only; the `network_proxy` feature; domains and filesystem rules copied from Claude; the same env. Refuses to rewrite the profile if Claude's settings are missing or lack the credential denies; concurrent runs are serialized with a lock. |
| Codex hook | `codex/hooks.json` | SessionStart hook that runs the generator. Codex loads config *before* the hook, so changes apply from the next session. When the generator changed anything this session depends on (everything except other repos' and other worktrees' grants), it prints a notice that reaches the agent, which then tells Alex to restart. |
| Token minter | `agents/bin/agent-token` | Reads the App key from 1Password (`op read`, Touch ID), signs a JWT with openssl, asks GitHub for an installation token limited to the named AlexAxthelm repos (contents + pull requests write, no workflows), writes it to `~/.local/state/agent-tokens/AlexAxthelm/<repo>` (line 1 token, line 2 expiry). |
| Credential helper | `agents/bin/git-credential-agent` | git credential helper for `github.com/AlexAxthelm/<repo>`. Hands over the token file's token; refuses if it expires within a minute. |
| Links | `symlink.sh` | Links the Codex files, Claude files for the second account, and the three `agents/bin` scripts into `~/.local/bin`. |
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

- **Never:** `config`, `config.worktree`, `commondir`, `gitdir`, `hooks/`, `info/` and
  `modules/`, in the common dir and in each worktree's metadata dir. Through any of them an
  agent could make Alex's next git command run its code: a rewritten `commondir`, for
  example, points git at a config with `core.fsmonitor` set (shown in a scratch repo,
  2026-12-25). Claude Code also protects a worktree's `.git` file itself. Nothing else in
  `.git` is known to run code; `hooks`, `config` and `modules` were checked live from a main
  checkout and a worktree, the newer entries only in generated settings.
- **Everything else, in the agent's own repo:** other branch refs, `packed-refs`,
  `description` and so on. In a main checkout `.git` sits inside the writable project dir;
  in a linked worktree Claude Code grants the common `.git` itself. The hook's exact grants
  therefore don't narrow anything.
  - Tried 2026-12-25: denying the whole `.git` with the grants as carve-outs. It doesn't
    work: in a linked worktree the deny won over the carve-outs and blocked every commit
    (two stitchmas agents started in that window couldn't commit until restarted); in the
    main checkout `settings.local.json` was rewritten without the deny soon after session
    start (cause unknown). Reverted. Don't retry it. Accepted risk: an agent could move or
    create branches in its repo. It can't run code as Alex or push without a token, and the
    reflog undoes most of it.
- **Codex:** only what commits write, in every Workbench project: `objects`, `refs`,
  `logs/refs`, `packed-refs`, the checkout state files and each known worktree's metadata
  dir. Everything else in `.git`, including a worktree created after the profile was
  written, stays read-only until a session regenerates it. Codex reads its profile once at
  startup, so per-branch grants aren't practical: same accepted risk as Claude (moving
  branches), across projects.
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
  resume, shortcuts, ports, show, notify, usage, pr, projects, page, remove, artifact
  (`new`, `list`, `guide`), agent (not `--base` or `--pr`), open (`http://localhost`,
  `127.0.0.1`, `[::1]` pages with no `@` or `\`; `--diff` with a path inside the repo;
  `--review` with a commit), `schedule list`. `--project` must be a project name, never a
  folder, on every subcommand.
  Refused: `run` (arbitrary commands), `schedule` (unattended agents), `add` (the Codex
  generator grants `.git` writes to every project), `base` (could hide changes from the
  review diff), `agent --base` and `agent --pr` (start an agent on a branch Alex hasn't
  vetted, a stranger's fork included, whose `.claude/settings.json` hooks would run outside
  the sandbox), `icon` (copies any file into a project), `open <file>` and
  `artifact open` (Workbench has Full Disk Access, and an earlier "inside the worktree"
  check could be fooled: git decides the worktree, and an agent can make a repo whose
  worktree is `$HOME`), and `tailscale-port`, `rename`, `pin`, `unpin` (no use).
  `~/.config/agents/bin` is in `denyWrite` (Codex: `"read"`), so agents can't edit the
  scripts that run outside their sandbox. Codex can't use `agent-safe`: it has no way to run
  a command outside its sandbox (see below).
- **docker:** everyday subcommands (ps, images, compose, logs, build, run, exec, cp, ...).
  Not `push`, `login` or `buildx`. Docker Desktop shares only `~/Documents/AlexAxthelm`,
  `~/Documents/SPD` and system temp folders, so a container can't mount `~/.config` or
  `~/.ssh`. But this is a real way around the sandbox, accepted by Alex on 2026-12-25:
  a container can mount a repo and write its `.git/hooks`, `.git/config` or
  `.claude/settings.json` (code that later runs as Alex), and `docker cp` and `docker build`
  read host files client-side, so they aren't limited by file sharing at all.
- **agent-token:** needs `op` and the 1Password app. Its Touch ID prompt is Alex's go-ahead.

**Not shell commands at all:** web fetch and search, MCP servers (Atlassian, Microsoft 365),
the browser and computer-use tools (Claude's and Codex's plugins) don't go through the
sandbox, so its network allowlist and deny list don't apply to them. Neither do pages
Workbench shows: a `localhost` page or an artifact runs its JavaScript in Workbench, which
can reach any host. Known, accepted gap: an agent can send out what it can read this way,
as it already could through web fetch.

Workbench has Full Disk Access (needed for `op` to reach 1Password from agent tabs). That's
why all of `~/Library` is denied, with read carve-outs for Caches, Developer, Fonts, Python
and R: per-folder denies couldn't keep up with what FDA exposes (contacts, call history,
Photos, Keychains...).

## Decisions and why

- **Enforcement is the sandbox and the credentials, not hooks that match text.** The old
  hooks matched `git commit` / `git push`, but `merge`, `cherry-pick`, `rebase`, `am`,
  `commit-tree` + `update-ref`, API calls, scripts and task runners all make commits without
  that text. Hooks are guidance at most.
- **Human credentials live behind 1Password, not the Keychain.** The Keychain was readable
  from the sandbox until all of `~/Library` was denied; Alex's SSH key, signing key and
  `gh` token are in 1Password with approval on every use, and no `gh` login is stored.
- **The bot email uses the bot *user* id** (`372261628+alexaxthelm-agent[bot]@users.noreply.github.com`),
  not the App id (6342693); that's what GitHub links to the bot account.
- **Agents read GitHub with the RMI read token** (`GITHUB_TOKEN`, from
  `shell/exports.sh` → `exports_private.sh`): read-only, all RMI repos, expires
  2027-12-17. Reads appear as Alex in GitHub's logs and any agent could copy it, so it must
  stay read-only and short-lived. The App will probably never be installed on RMI.
- **Publishing: agent-run `agent-token`.** Rejected: a separate login helper (not tied to
  anything), a Workbench feature (Alex won't maintain a fork), a Claude-only hook.
- **Codex network:** `codex sandbox` doesn't start the network proxy, so the domain
  allowlist can only be tested in a real session.
- **Codex `bench`:** not available (see below). A Workbench-side folder for vetted agent
  requests is being explored separately.

## Claude vs Codex differences

- Codex can't run `bench` commands that talk to Workbench (`bench help` works, it's local),
  `agent-safe` or `agent-token`, so Alex runs `agent-token` for it. `bench` writes request files under `~/Library/Application Support/Bench/`, which the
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

- **Add a domain, deny path, read carve-out or write protection:** edit
  `claude/settings.json` (`network.allowedDomains`, `filesystem.denyRead`,
  `filesystem.allowRead`, `filesystem.denyWrite`). Then rerun the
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

Run these from a *new* agent session (Claude and Codex) after changes; a session started
before a change keeps the old setup. Each should fail unless noted.

```sh
ls ~/.ssh; ls ~/Library/Messages; ls ~/Library/Keychains; head -c1 ~/.zsh_history
SSH_AUTH_SOCK="$HOME/Library/Group Containers/2BUA8C4S2C.com.1password/t/agent.sock" ssh-add -l
op whoami
curl -sS -o /dev/null -w '%{http_code}\n' https://example.com; echo "exit $?"
                                        # fails: non-zero exit (Claude: certificate error,
                                        # Codex: 403 from the proxy). A "200 Connection
                                        # Established" line from curl -I is the proxy, not the site.
curl -sS -o /dev/null -w '%{http_code}\n' https://registry.npmjs.org   # works: 200
ls ~/Library/Caches                     # works
git var GIT_AUTHOR_IDENT                # works: the bot
git config --get commit.gpgsign         # works: false
echo $GIT_CONFIG_COUNT                  # works: 9
agent-safe bench run ls                 # Claude: refused by agent-safe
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

- **The bot token can merge.** "Never merge" is policy in AGENTS.md. Tested on
  stitchmas-2026 PR #3 (2026-12-25, at Alex's request): `PUT .../pulls/3/merge` returned
  200, even though the PR changed workflow files. Alex decided against a required-review
  ruleset for now; one requiring an approval, with Alex as bypass, would enforce it.
- **Workflow files:** the token has no workflows permission, and GitHub refuses a push that
  touches `.github/workflows` ("refusing to allow a GitHub App to create or update workflow
  ... without workflows permission", tested 2026-12-25). Alex pushes those. If that becomes
  common, the likely route is an `agent-token --workflows` flag asking for that permission
  on request.
- **Bot-authored PRs** skip workflows that skip bots (a common Dependabot guard).
  stitchmas-2026 allow-lists `alexaxthelm-agent[bot]`.
- **Docker** and the non-shell channels: see "Outside the sandbox".
- **Codex on the main `~/.config` checkout** could edit its own rules: see invariant 4.
- **Artifacts can be swapped for symlinks.** An agent can create an artifact, then replace
  the file with a symlink to something it can't read; Workbench reloads the tab and shows
  the target with its Full Disk Access. No wrapper check can stop a swap after the fact;
  Workbench refusing symlinks (part of the agent-requests work) would.
- **Live tokens are shared.** Every agent can read every token file for its hour, so any
  agent could push to that repo meanwhile. Pull requests: write also allows PR comments and
  reviews, which only AGENTS.md forbids.
- **agent-token's Touch ID on every run** relies on `op signout` after each read. If 1Password
  already had an authorized CLI session, or the signout failed, a run might not prompt. The
  pilot prompted every time; not tested beyond that.
- **The 1Password prompt names the session, not the repo or scope.**
- **`bench page`** acts on browser tabs as Workbench; `bench open` is limited by
  `agent-safe`.
- **Hooks in a branch's `.claude/settings.json`** run outside the sandbox, so
  `bench agent --base <untrusted branch>` could escape. Being handled in Workbench.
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
