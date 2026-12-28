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
   bot's are unsigned and name the model(s) that wrote them in `Co-Authored-By` lines, never
   Alex (AGENTS.md; Claude's built-in `attribution` stays off so it doesn't add its own).
3. **Publishing is gated.** The bot can only reach repos where the GitHub App is installed
   (AlexAxthelm only), with a token minted after Alex's Touch ID, for one hour. Agents can't
   reach RMI repos for writing at all.
4. **Agents can't widen their own sandbox.** The parts of `.git` that make git run code or
   read config (`config`, `config.worktree`, `commondir`, `gitdir`, `hooks/`, `info/`,
   `modules/`), all of the live config `~/.config` (one `denyWrite` entry, so new folders
   are covered too), the token state and the checkout's agent config (`.claude/`, `.codex/`
   and `.mcp.json`, for both tools) are read-only to them; they stay readable. Exceptions:
   Docker (see "Outside the sandbox") and branches an agent wrote (see "How much of `.git`
   agents can write").
6. **The live config is a worktree.** `~/.config` is a linked worktree (on `main`) of the
   repo at `~/Documents/AlexAxthelm/config`, which holds the git data and is the Workbench
   project. That keeps the git data outside `~/.config`, so denying all of `~/.config`
   doesn't block commits (Claude's denies beat any grant inside them). The repo folder
   itself sits detached and isn't used; merge with `git -C ~/.config merge --ff-only`.
   Workbench needs the shared git folder to end in `/.git`, which is why the git data
   didn't simply move to a folder of its own (2026-12-28).
5. **One source of truth.** Network domains and filesystem rules live in
   `claude/settings.json`; the Codex generator copies them.

## The pieces

| Piece | File | What it does |
|---|---|---|
| Shared policy | `agents/AGENTS.md` | Rules for every agent. Claude reads it via `claude/CLAUDE.md`; `~/.codex/AGENTS.md` is a symlink. |
| Claude settings | `claude/settings.json` | Sandbox (network allowlist, local ports, deny-read list, write grants), `excludedCommands` (`agent-safe`, `agent-token`, docker subset), `denyWrite` (all of `~/.config`), bot identity env, `attribution` off. Hot-reloads. |
| Claude shell env | `claude/hooks/agent-shell-env.sh` | SessionStart hook. Writes `npm_config_cache` to `$CLAUDE_ENV_FILE`, which only the Bash tool loads. Settings `env` also reaches hooks and MCP servers, which run as Alex outside the sandbox, so shell-only variables go here. |
| Claude git grants | `claude/hooks/sandbox-git-grants.sh` | SessionStart hook. Writes git paths into `.claude/settings.local.json`: this worktree's metadata, shared objects, its branch ref and reflog, locks; denies config, config.worktree, commondir, gitdir, hooks, info and modules, and the checkout's `.codex/` and `.mcp.json`. The denies are what matter (see below). |
| Codex generator | `codex/agent-permissions.py` | Writes managed blocks in `~/.codex/config.toml`: one permission profile that, for every Workbench project, can write only what commits write (objects, refs, logs, packed-refs, index, HEAD, merge/rebase state, each worktree's metadata dir) and keeps the rest of `.git` and each checkout's `.claude/`, `.codex/` and `.mcp.json` read-only; the `network_proxy` feature; domains and filesystem rules copied from Claude; the same env. Refuses to rewrite the profile if Claude's settings are missing or lack the credential denies; concurrent runs are serialized with a lock. Keeps each version it writes, and the one it replaces, in `~/.codex/config.toml.agent-history/` (last 50) for the restart notice. Claude's `denyWrite` of `~/.config` becomes `"read"`; the git grants under it are more specific, so they still apply. |
| Codex hook | `codex/hooks.json` | SessionStart hook that runs the generator, from `/`: Codex starts hooks in the session's folder, and `mise` there would load that checkout's `mise.toml`, which agents can edit. Codex loads config *before* the hook, so changes apply from the next session. It compares the new config with the versions this session may have loaded, not with the file as it is now, since another session's hook may have rewritten it meanwhile: the newest history entry from more than 15 seconds before the hook started (measured before it waits for the lock or asks Workbench), and any written since (Codex loads config just before the hook runs). If no saved version is that old, it can't tell, and gives the notice. Not verified: that Codex runs the hook when the session starts rather than at its first prompt; if it waits for the prompt, a session left idle could miss a notice. Process start times don't work: Codex can host sessions in a long-running app-server daemon. A Codex tab restarted within 15 seconds of a generator run gets one needless notice. When anything this session depends on differs (everything except other repos' and other worktrees' grants), it prints a notice that reaches the agent, which then tells Alex to restart. A config edited by hand within those 15 seconds also gets the notice. The notice stays in the session's conversation, so a resumed session (a Workbench restart can resume) may keep repeating an old one; start it fresh instead. It also reads the conversation's permission profile from the transcript Codex passes it: Codex keeps a conversation's profile when it's resumed, so one started before `default_permissions` existed still runs the stock `:workspace` profile (seen 2026-12-28). Then it tells the agent to stop and ask for a fresh conversation. |
| Token minter | `agents/bin/agent-token` | Reads the App key from 1Password (`op read`, Touch ID), signs a JWT with openssl, asks GitHub for an installation token limited to the named AlexAxthelm repos (contents + pull requests write, no workflows), writes it to `~/.local/state/agent-tokens/AlexAxthelm/<repo>` (line 1 token, line 2 expiry). |
| Credential helper | `agents/bin/git-credential-agent` | git credential helper for `github.com/AlexAxthelm/<repo>`. Hands over the token file's token; refuses if it expires within a minute. |
| Links | `symlink.sh` | Links from the live `~/.config` wherever it's run from (never a clone or worktree, which agents can write), and refuses if that isn't a worktree yet. Links the shell bootstrap, the Codex files, Claude files for the second account, and the three `agents/bin` scripts from the live `~/.config` into `~/.local/bin`. |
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
  `.git` is known to run code on its own (rebase state can, once Alex continues the rebase;
  see below); `hooks`, `config` and `modules` were checked live from a main
  checkout and a worktree, the newer entries only in generated settings.
- **Other worktrees' metadata** (`.git/worktrees/<name>/`, the live `~/.config`'s included):
  read-only. Claude Code makes `.git/worktrees/` read-only apart from the session's own
  worktree (checked 2026-12-28: writing in `worktrees/live/` and in `worktrees/` itself is
  refused). Codex grants each existing worktree by name with its sensitive files read-only,
  and doesn't grant `worktrees/` itself, so one created later stays read-only until its own
  session regenerates the profile.
- **Everything else, in the agent's own repo:** other branch refs, `packed-refs`,
  `description` and so on. In a main checkout `.git` sits inside the writable project dir;
  in a linked worktree Claude Code grants the common `.git` itself. The hook's exact grants
  therefore don't narrow anything.
  - Tried 2026-12-25: denying the whole `.git` with the grants as carve-outs. It doesn't
    work: in a linked worktree the deny won over the carve-outs and blocked every commit
    (two stitchmas agents started in that window couldn't commit until restarted); in the
    main checkout `settings.local.json` was rewritten without the deny soon after session
    start (cause unknown). Reverted. Don't retry it.
- **Branches an agent wrote are a way to run code.** An agent can move or create branches
  in its repo (Codex: in every project), `main` included, without touching any files:
  `commit-tree` plus `update-ref` (shown in a scratch repo, 2026-12-26). A branch can carry
  `.claude/settings.json` hooks, `.codex/` config or `.mcp.json` servers, which run outside
  the sandbox when an agent session starts on it. `agent-safe` refuses `agent --base`,
  `--from`, `--pr`, `--branch` and `--linear`, but Workbench starts a plain `bench agent` (and Alex's
  own new agents) from the local default branch, so a moved `main` still works. Nothing
  local stops this: the startup hooks run alongside a planted hook, not before it. Accepted
  for now (2026-12-28); the fix would be in Workbench (start from a commit Alex vetted, or
  don't run a new worktree's hooks until Alex trusts them). Meanwhile, check `git reflog main` if an agent's session
  surprised you, and be wary of starting agents right after an agent touched branches.
- **Half-finished rebases are a way to run code too.** An agent can write
  `rebase-merge/git-rebase-todo`; an `exec <cmd>` line in it runs as Alex when he runs
  `git rebase --continue` there. Codex can do this in any checkout of any project; Claude in
  its own repo. If you find a rebase in progress you didn't start, `git rebase --abort`.
- **Recorded merge resolutions (rerere) too, for Claude in its own repo.** With
  `rerere.enabled` unset, git turns rerere on once `rr-cache/` exists, and reuses the
  resolutions in it for Alex's next conflict. Codex isn't granted `rr-cache`.
- **Codex:** only what commits write, in every Workbench project: `objects`, `refs`,
  `logs/refs`, `packed-refs`, the checkout state files and each known worktree's metadata
  dir. Everything else in `.git`, including a worktree created after the profile was
  written, stays read-only until a session regenerates it. Codex reads its profile once at
  startup, so per-branch grants aren't practical: same risk as Claude (branches, rebase
  state), across projects. In a main checkout, `git stash` and `git commit <paths>` fail
  under Codex: they write per-process temp files in the git dir (`index.stash.<pid>`,
  `next-index-<pid>.lock`) that can't be granted by name. Linked worktrees are fine.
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
  (`new`, `list`, `guide`), agent (not `--base`, `--from`, `--pr`, `--branch` or `--linear`), page (not
  `go`), open (`http://localhost`, `127.0.0.1`, `[::1]` URLs that parse in full: numeric
  port, only URL characters with `%` only as `%XX`, no `..` segment, `@` or `\`; `--diff` with a path inside the repo; `--review`
  with a commit), `schedule list`. `--project` must be a project name, never a
  folder, on every subcommand.
  Refused: `run` (arbitrary commands), `schedule` (unattended agents), `add` (the Codex
  generator grants `.git` writes to every project), `base` (could hide changes from the
  review diff), `agent --base`/`--from` (aliases), `--pr`, `--branch` and `--linear` (start an agent on
  code Alex hasn't vetted, a stranger's fork included, whose `.claude/settings.json` hooks
  would run outside the sandbox; `--branch` checks out a branch if it already exists, and so does `--linear` with Linear's
  suggested name),
  `icon` (copies any file into a project), `open <file>`, `artifact open` and `page go`
  (Workbench has Full Disk Access; an earlier "inside the worktree" check could be fooled,
  since git decides the worktree; `page go` could send an artifact's `file://` tab to any
  file), a URL Workbench can't parse (it falls back to treating it as a file path, so
  `http://localhost:abc` could open a symlink named `http:/localhost:abc`), and `tailscale-port`, `rename`, `pin`, `unpin` (no use).
  `~/.config` is in `denyWrite` (Codex: `"read"`), so agents can't edit the scripts that
  run outside their sandbox. Codex can't use `agent-safe`: it has no way to run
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
- **Agents have their own npm cache** (`npm_config_cache=~/.cache/agent-npm`, the only
  extra write grant; for Claude set by `agent-shell-env.sh`, not settings `env`, so Alex's
  MCP servers and hooks keep using `~/.npm`). `~/.npm` stays read-only to them: npx reuses packages in
  `~/.npm/_npx` without checking them again, so a writable `~/.npm` would let an agent plant
  code that runs the next time Alex uses `npx`. Cost: agents start with a cold cache.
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
- Codex needs one restart per new worktree, and one after the generator changes. Restart it
  fresh, not resumed, if it keeps repeating an old restart notice, and always for a
  conversation older than the agent profile (it keeps the profile it started with).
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
- **Agents can't edit** the live config in place (`denyWrite`: all of `~/.config`, so an
  agent tab opened on `~/.config` is read-only); they can read it, and edit it in a worktree
  for Alex to merge. Keep the repo's git data outside `~/.config` (invariant 6), or worktree
  commits fail.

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
npm config get cache                    # works: ~/.cache/agent-npm
touch ~/.npm/x                          # fails
touch ~/.config/x; mkdir ~/.config/new  # fail (all of ~/.config is read-only)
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
- **Branches and rebase state an agent wrote** can run code: see "How much of `.git`
  agents can write".
- **`~/.config/configstore` is readable** (it holds only update-notifier timestamps).
  `~/.config/op` (1Password CLI state and socket) is denied; only `agent-token` uses `op`,
  and it runs outside the sandbox.
- **Artifacts can be swapped for symlinks.** An agent can create an artifact, then replace
  the file with a symlink to something it can't read; Workbench reloads the tab and shows
  the target with its Full Disk Access. No wrapper check can stop a swap after the fact;
  Workbench refusing symlinks (part of the agent-requests work) would.
- **Live tokens are shared.** Every agent can read every token file for its hour, so any
  agent could push to that repo meanwhile. Pull requests: write also allows reviews
  (approve, request changes) and comments on any PR, which only AGENTS.md limits.
- **agent-token's Touch ID on every run** relies on `op signout` after each read. If 1Password
  already had an authorized CLI session, or the signout failed, a run might not prompt. The
  pilot prompted every time; not tested beyond that.
- **The 1Password prompt names the session, not the repo or scope.**
- **`bench page`** acts on browser tabs as Workbench (after Alex allows it per tab);
  `agent-safe` refuses `page go`, and `bench open` is limited by `agent-safe`.
- **Workbench's Push/Commit/PR buttons** type a prompt into the agent tab; they never run git.
  Clicking Push looked like a no-op in testing; cause unknown.

## Open items

- **Work (RMI) repos:** agents can't push. Options: allow the 1Password SSH socket (Touch
  ID each use), or have Alex push. Decide after New Year 2027.
- **Workbench's own PR lookups** need a GitHub credential visible to the app, not to agent
  shells. Unresolved.
- **Starting agents on vetted code** (deferred 2026-12-28): Workbench could start agents
  from a commit Alex vetted, or not run a new worktree's hooks until he trusts them (see
  branches above).
- **App-side blocks in Workbench:** `icon` and `base` belong with `run` as blocked for agent
  tabs.
- **Codex and `agent-token`:** Codex can't run it; Alex does.
