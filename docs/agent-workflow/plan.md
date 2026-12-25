# Agent workflow rework: plan

Status: **draft for review, 2026-12-21.** No live config has changed. Tests ran only in
throwaway repos under `/private/tmp`, with dummy credentials; real credentials were checked
for reachability only, and their contents were never read out. The Codex session's draft
(`.bench/artifacts/agent-workflow-discussion-draft.html` in the codex worktree) has the Codex
test detail. This file is the merged plan.

## Context

The current guardrails assume that every commit and publish goes through Alex: commit and
push are denied, the hook blocks them, and CLAUDE.md requires same-message approval. That
worked for one-agent desktop sessions. It hurts with Workbench running many worktrees across
projects, because every small step needs a round trip.

The aims:

- Agents work autonomously in **local, bot-authored commits** (for example, "address points
  1–6, each as a separate commit").
- Publishing is a separate gate.
- Agents can **never silently act as Alex**.
- The same rules apply to Claude and Codex, and to work and personal repos.

## Decisions (from discussion)

| Action | Personal repos | Work repos |
|---|---|---|
| Edit / test / inspect | Autonomous within task | Same |
| Local commits | Autonomous, bot author and committer, **no co-author**, model trailer only if known from runtime | Same |
| Push | Only after an explicit "publish/open a PR". Later pushes to that PR are covered (within reason; let CI run between pushes). Uses the **bot** credential. | Agent may push a branch over **Alex's SSH key, with Touch ID approval every time**. GitHub shows the push as Alex's and the commits as the bot's. |
| Open PR | Bot opens it when told | Alex opens it |
| Approve / merge / release | Alex only. Approving a bot PR is enough sign-off. | Alex only |
| Jira / Confluence | Deferred (MCP now exists) | Deferred |

## How Claude committed past the old guardrails

The hook and deny rules match only the text `git commit` / `git push`. `merge`, `revert`,
`cherry-pick`, `rebase`, `am`, `commit-tree`+`update-ref`, `gh api` contents writes, scripts,
`mise`/`make` tasks and skills all create commits without that text. From now on, hooks are
guidance. Enforcement comes from the sandbox and from what credentials the agent can reach.

## Test evidence

### Claude sandbox (2.1.353, headless `claude -p`)

Test folder: `/private/tmp/claude-agent-policy.kWQcti`. The probe is `probe.sh`, and the
settings tested are `baseline.json` and `candidate.json`.

| Check | No sandbox (today) | Default sandbox | Candidate settings |
|---|---|---|---|
| 6 bot-authored commits in linked worktree | ✅ | ❌ blocked (git metadata is outside the worktree) | ✅ |
| Sibling worktree commit / shared `.git/config` write / write outside worktree | allowed | denied | denied |
| Dummy credential files (direct and via symlink) | readable | **readable** | denied |
| Real `~/.ssh/id_ed25519` | **readable** | denied (built-in credential preset) | denied |
| Real SSH agent socket | **reachable** | denied | denied |
| Network | open | everything blocked (no prompt in `-p` mode) | allowlist only (`api.github.com` 200, `example.com` blocked) |
| `GITHUB_TOKEN` | **present** | **present** | **present, even when overridden in `env`** ⚠️ |
| Dummy macOS Keychain item | – | – | **readable** ⚠️ |
| `attribution: {commit:"", pr:""}` | – | – | ✅ no Co-Authored-By trailer |

What the candidate settings contain:

- `sandbox.enabled`, `autoAllowBashIfSandboxed`, `allowUnsandboxedCommands: false`
  (no escape hatch) and `failIfUnavailable`.
- `filesystem.allowWrite`: this worktree's `.git/worktrees/<wt>`, `objects`, its own branch
  ref and reflog plus their `.lock` files, and `packed-refs.lock`.
- `denyWrite`: the shared `.git/config`.
- `denyRead`: `~/.ssh`, `~/.config/gh` and the dummy credentials.
- `network.allowedDomains` with `strictAllowlist`.
- `env` for the bot identity, plus `commit.gpgsign=false`, `gc.auto=0` and
  `maintenance.auto=false` through `GIT_CONFIG_*`.

Findings:

1. **`GITHUB_TOKEN` leaks** because `shell/exports_private.sh` (gitignored) exports it, and the
   agent's shell sources the user's shell startup files. That re-export beats the settings
   `env` override. (This is the likely mechanism; to be confirmed during the fix.)
2. **The Keychain is not a hiding place.** Anything in the login keychain that a tool can read
   without a prompt can also be read by a sandboxed agent. Human write credentials must live
   behind 1Password Touch ID instead.
3. Codex matched this independently, in its own sandbox with a custom permission profile:
   6 sequential commits passed, 2 concurrent worktrees passed, and everything that should be
   denied was denied. It needs the same write grant on `packed-refs.lock` (git commit itself
   takes that lock).

**Not yet tested:**

- real Workbench session launch with these settings
- MCP, browser and computer-use channels (these run outside the shell sandbox in both tools)
- 1Password socket behaviour
- fetch and push
- bot token refresh

## Reset to stock (2026-12-21, Alex's decision)

Agent config on this branch went back to stock, keeping only the mechanics the identity design
needs. Instructions get added back as gaps show up.

- `claude/CLAUDE.md`: the config-path note plus `@~/.config/agents/AGENTS.md`. Nothing else.
- `claude/settings.json`:
  - **kept:** the 3 original UI keys, plus `sandbox`, `env` (bot identity), `attribution` and the
    SessionStart `sandbox-git-grants.sh` hook
  - **removed:** the whole `permissions` block (acli denies, git commit/push denies, plan-mode
    default)
- **Removed:** `claude/hooks/agent-guard.sh` and `codex/rules/agent-policy.rules`. Push and
  credential use are blocked by the sandbox and by unreachable or read-only credentials rather
  than by text matching. What we lose is a friendly error message, and protection against an
  agent committing under Alex's *name* through an inline override. It still can't sign or push
  as him.
- `agents/AGENTS.md`: slimmed to identity, local commits without asking (stock Claude only
  commits when asked), the publishing rules, no comments, and "stop when blocked".
- `.gitignore`: dropped the unused re-includes (`claude/commands/`, `claude/agents/`,
  `claude/keybindings.json`).
- The Codex generator and `hooks.json` are unchanged.

The status notes below predate this reset. Their mentions of the guard and the rules file are
historical.

## Phase 1 status (uncommitted on this branch)

Claude adapter: **implemented and tested** in a throwaway repo
(`/private/tmp/claude-agent-policy.kWQcti`, with the hook paths pointed at this branch).

- `agents/AGENTS.md`: the shared policy. `claude/CLAUDE.md` imports it.
- `claude/settings.json`:
  - sandbox on, with no escape hatch and network allowed only for GitHub and package registries
    (other hosts prompt)
  - credential paths denied
  - bot env and `GIT_CONFIG_*`
  - `attribution` empty
  - `git commit` deny removed; `git push` deny kept
- `claude/hooks/sandbox-git-grants.sh` (SessionStart): writes exact per-worktree git grants into
  `.claude/settings.local.json`, which is gitignored globally. Claude applies them in the same
  session. Tested in a linked worktree and in a main checkout: 6 commits, amend and rebase
  allowed; sibling worktree, shared config, hooks and outside writes all denied.
- `claude/hooks/agent-guard.sh` replaces `block-git-write.sh`. All 25 unit cases pass, covering:
  - push blocked
  - `--no-verify` blocked
  - config writes and `-c`/env/`--author` identity overrides blocked
  - ref plumbing blocked
  - gh writes and GraphQL mutations blocked; reads allowed
  - commits by anyone other than the bot blocked

  A real Claude session's direct `git commit` passed the guard with the bot identity.

Remaining for Phase 1:
- [ ] Alex creates the GitHub App; then replace `372261628` with the bot user id.
- [x] `GITHUB_TOKEN`: Alex's fine-grained token, said to be read-only, so it stays as the agents' read credential for repos the App can't see. Alex to confirm its permissions at github.com/settings/personal-access-tokens.
- [x] Codex adapter: implemented and tested with option (a) plus a self-updating SessionStart hook.
  - `codex/agent-permissions.py` writes a managed section of `~/.codex/config.toml`:
    `default_permissions`, the `alexaxthelm-agent` profile and `shell_environment_policy.set`.
    Repos come from `bench projects` plus the session cwd. Each repo's `.git` is writable;
    `config`, `hooks`, `info`, `modules` and `config.worktree` are read-only; each worktree gets
    an explicit write entry, because Codex's built-in workspace `.git` rule otherwise wins.
    Credential paths are denied. The result is checked with tomllib before it's written, and the
    script is idempotent.
  - `codex/hooks.json`: runs the script via mise Python 3.12. System python3 is 3.9, which has
    no tomllib.
  - `codex/rules/agent-policy.rules`: forbids push, `--no-verify`, identity config, ref
    plumbing and gh PR/issue writes. Checked with `codex execpolicy check`.
  - `symlink.sh` links `AGENTS.md`, `hooks.json` and the rules file into `~/.codex`. It does
    not link `config.toml`, which the Codex app rewrites.
  - Tested with `codex sandbox` and a temporary `CODEX_HOME` holding a copy of the real config:
    in both a worktree and a main checkout, 6 bot commits, amend and rebase allowed; shared
    config and hooks denied; real `~/.ssh`, `~/.config/gh` and the SSH agent denied; the bot
    env applied. The sibling worktree is writable (accepted trade-off). Network is off (the
    `:workspace` default, same as today).
  - Untested: whether the SessionStart write applies in the same session (if not, the hook
    tells the model to ask for a restart); hook trust via `/hooks`; real Workbench launch.
- [ ] Codex agent review of the Codex adapter.
- [ ] Validate in real Workbench sessions after merge.

## Design

### Shared policy: `agents/AGENTS.md` (new)

One instruction file. Claude reads it via `@agents/AGENTS.md` in `claude/CLAUDE.md`, and
`~/.codex/AGENTS.md` is a symlink to it. It covers:

- **Commit freely** in small logical commits. One instruction covers the whole task. Stop and
  report at the end, with what changed, how to review it locally and preview links.
- **Commit message conventions:** no `Co-Authored-By` for unreviewed work, and an
  `Agent: <model id>` trailer only when the model knows its id from its runtime.
- **Publish gate:**
  - Initial push or PR on personal repos: only when Alex asks.
  - Follow-up pushes to an authorized PR are covered. Check CI between pushes.
  - Work repos: the agent may push when asked (Touch ID gates it). Alex opens the PR.
- **Never:** merge, approve, release, force-push a shared or default branch, `--no-verify`, or
  change git or credential config.
- **Comments and review replies:** separate permission (see open question 2).

### Identity

- **Bot identity:** the env sets `GIT_AUTHOR_*` and `GIT_COMMITTER_*` per tool, so nothing in the
  shared git config changes. The tracked `git/config` (Alex, work email) stays as the default
  for Alex.
- **Bot email:** create the GitHub App in Phase 1 (creation only, no installation) so the
  `<id>+<slug>[bot]@users.noreply.github.com` email is stable from the very first commit.
  Installing the App waits for Phase 3.
- **No human tokens exported at all** (default-deny; replaces the earlier `AGENT_SESSION` idea).
  `GITHUB_TOKEN` comes out of `exports_private.sh`. Alex's `gh` moves to the 1Password plugin
  in Phase 2, so the removal lands together with that replacement and Alex's `gh` keeps
  working throughout.
- **Bot noreply email:** `<bot USER id>+alexaxthelm-agent[bot]@users.noreply.github.com`. The id
  is the bot *user* id from `gh api /users/alexaxthelm-agent%5Bbot%5D`, not the App's
  registration id.

### Claude adapter (`claude/settings.json`, `claude/hooks/`)

- Add the `sandbox` block. The settings are global, so the git metadata grants have to be
  generic (see technical risk below).
- Add `attribution: {"commit": "", "pr": ""}` and the `env` block (bot identity, `GIT_CONFIG_*`).
- Remove `Bash(git commit:*)` from `deny`. Keep `git push` on `ask` until Phase 3.
- Rewrite `block-git-write.sh` → `agent-guard.sh` as guidance:
  - Block a commit when `git var GIT_AUTHOR_IDENT` isn't the bot.
  - Block `gh pr merge`, `--no-verify`, force pushes to the default branch, and `git config`
    writes.
  - Block push or PR when the remote owner isn't on the allowlist, unless the push goes over SSH
    to work repos, which is Phase 3.
- Rewrite the `claude/CLAUDE.md` Git section to defer to AGENTS.md. Keep the external-services
  write rule for everything except git and GitHub publishing as now defined.

### Codex adapter (`codex/`, newly tracked; `symlink.sh`)

- Track `config.toml` (minus machine-specific plugin paths, if those prove noisy) and `rules/`.
  Link `AGENTS.md`.
- Add a permission profile mirroring the Claude grants: the one the Codex agent validated, with
  credential deny-read, worktree git metadata writes, and a read-only shared config.
- Set the same env through `shell_environment_policy.set`.
- Profiles are beta, so they need validating under a real Workbench launch.

### Technical risk: generic git metadata grants

The tested grants used exact paths for one repo and worktree. Global settings need one of:

- **(a) Glob grants** for any repo's `.git/{worktrees,objects,refs/heads,logs}/**` plus
  `packed-refs.lock`. This loses the "sibling branch denied" property, which is acceptable
  because it's about tidiness, not identity. It needs a test of whether macOS sandbox globs
  work here.
- **(b) A small `agent-sandbox-init` script** that writes per-repo
  `.claude/settings.local.json` and a Codex profile from `git rev-parse --git-common-dir`.
- **(c) A launcher wrapper,** if Workbench lets you configure the agent command.

**Preferred: (b), generated exact paths** (Codex review). Writes go only to this worktree's
metadata, shared objects, its own branch ref, reflog and locks. The common `config`, `hooks/`,
`info/` and `config.worktree` stay **read-only**: writing a hook amounts to running code
outside the sandbox. Use (a) only if (b) can't be wired into session start, and then with
explicit deny rules for config and hooks. Generic grants, amend/rebase and real Workbench
loading all still need tests; current evidence covers ordinary commits only.

### Human identity hardening (vendor-independent layer)

- **SSH key:**
  - Move the GitHub SSH key into 1Password and set the SSH agent to approve
    **"Every time"** (one toggle, reversible).
  - Delete the plaintext `~/.ssh/id_ed25519` only after confirming that push and fetch work,
    and that the key is backed up in 1Password.
- **Commit signing:**
  - Sign Alex's commits with an SSH key from 1Password: `gpg.format=ssh`, `user.signingkey`,
    `commit.gpgsign=true` in `git/config`.
  - Each signed commit asks for Touch ID, and a rebase asks once per commit it rewrites. Watch
    whether that gets annoying.
  - A signature shows the key was used. It does not show the diff was reviewed.
- **Alex's `gh` token:**
  - Take `GITHUB_TOKEN` out of `exports_private.sh` for agent sessions.
  - Better: use the 1Password shell plugin for `gh`, so Alex's own `gh` asks for Touch ID and
    no token sits on disk or in the Keychain.
  - Check that Workbench's own PR lookups still work, because Workbench is an app, not an
    agent shell.
- **Plaintext secret sweep:** check `exports_private.sh`, `acli` credentials, `.Renviron` and
  similar.
- **GitHub enforces the App's scope:** bot credentials only reach repos where the App is
  installed.
- **Optional:** LuLu or Little Snitch for per-app egress, independent of either vendor's
  sandbox.

### Publication (Phase 3)

- Install the App on selected personal repos with these permissions:
  - Contents: read/write
  - Pull requests: read/write
  - Issues: read/write, *only if replies are allowed*
  - Metadata: read
  - Webhook: off
- `agent-gh-token` helper:
  - Mints a token from the App private key, which is stored in 1Password or the Keychain. Note
    finding 2: the agent can read the private key indirectly through the helper. That is by
    design, because the bot's scope is the limit.
  - Acts as a git credential helper for HTTPS push.
  - Puts a `gh` shim on the agent `PATH`.
  - Agent env: `pushInsteadOf` maps SSH to HTTPS for allowlisted owners only.
- **Work pushes:** allow the 1Password agent socket in the sandbox
  (`network.allowUnixSockets`). Every use prompts Touch ID.
  - **Fetch:** if agent fetches cause too many prompts, use HTTPS with a read-only token for
    fetch only.
- **Pilot on one personal repo.** Check:
  - the bot is the PR author
  - Alex can approve the PR
  - the bot is refused on an RMI repo
  - token expiry is handled
  - concurrent sessions work
  - what squash-merge does to authorship

## Phases and verification

1. **Local autonomy.** This phase is *not* identity-safe yet: plaintext and Keychain credentials
   and the non-shell channels remain until Phase 2.

   Contents:
   - `agents/AGENTS.md`
   - Claude and Codex adapters
   - create the App (for its email only)
   - `GITHUB_TOKEN` removal is staged here but lands with the Phase 2 `gh` replacement

   *Verify:* rerun `probe.sh` in a real Workbench Claude session and a real Codex session in a
   scratch repo. Then give a "points 1–6 as separate commits" task in a real repo and confirm 6
   bot commits, no prompts, no trailer, push still blocked, and hook/config writes denied.
2. **Human identity hardening:**
   - 1Password SSH key, "Every time"
   - signing
   - remove the plaintext key
   - `gh` via 1Password plugin
   - secret sweep

   *Verify:*
   - Alex's push prompts Touch ID.
   - A signed commit shows Verified.
   - In an agent session, `ssh-add -l`, reading `~/.ssh` and `gh auth token` all fail.
   - Workbench PR status still works.
3. **Publication:** App install, token helper, guard updates, then the personal-repo pilot
   (checks above). Then a work-repo push with Touch ID.
4. **Later:** Jira via MCP, optional LuLu, and a review of MCP/browser channels.

## Resolved (2026-12-21)

1. **History editing:** agents may amend, fix up or rebase their *own unpublished* commits.
   Never after a push.
2. **Comments and review replies:** deferred. Leaning towards personal repos only, and
   **never under Alex's identity**.
3. **Bot PRs:** draft or ready, as appropriate. Draft is the default when unsure.
4. **Bot name:** `alexaxthelm-agent`.
5. **Applies to all agents,** Codex config tracked here included. The design must not rely on
   each tool opting in, so it is **default-deny**:
   - no human tokens exported by shell startup at all, whatever the session;
   - human credentials live behind 1Password Touch ID;
   - a new agent tool (for example Antigravity) still gets nothing by default.
   Each tool still needs its own adapter (instructions, sandbox and env).

## Phase 2 decisions (2026-12-24)

- **SSH:** `id_ed25519` (GitHub key 156704468, used for personal and RMI repos) is in
  1Password. Approval is per request (Touch ID every time). `~/.ssh/config` is only
  `Host *` → `IdentityAgent` the 1Password socket. Push and fetch prompt; confirmed.
- **Signing:** all of Alex's commits, SSH format, via `op-ssh-sign` (`git/config`). Agent
  sessions override `commit.gpgsign=false` through `GIT_CONFIG_*`.
- **Alex's `gh`:** 1Password shell plugin with a new token of its own. The plugin is loaded
  in `zshrc` only outside agent shells (`CLAUDECODE`, `CODEX_SANDBOX`, `CODEX_THREAD_ID`).
  `gh auth logout` found no stored login, so nothing sits in the Keychain.
- **Agents' read token (changes Resolved 5 for now):** the existing fine-grained token stays
  in `exports_private.sh` as the agents' GitHub read credential, on purpose. Reads show up as
  Alex in GitHub's logs but leave no mark on PRs or commits. Any agent could copy it, so keep
  it read-only, scoped and short-lived.
  It is `ghcli-RMI-MBA`: owner RMI org, all RMI repos, read-only, no org permissions,
  expires 2027-12-17. Agents have no token for personal repos (public reads still work
  without one) until Phase 3.
- **RMI:** the App will probably never be installed on RMI's org. Agents keep the read token
  for RMI repos. Phase 3 bot publishing is for personal repos only; RMI pushes stay Alex's.

### Agent-session check (2026-12-24, Claude sandbox)

- `~/.ssh`: not readable. `ssh-add -l` on the default and the 1Password socket: "Operation not
  permitted". `ssh git@github.com`: no DNS (network goes through the proxy only). No prompt.
- `op whoami`: "no account found"; `op plugin run -- gh`: needs app integration. The sandbox
  blocks `op` from reaching the 1Password app. Workbench says that may be macOS (Workbench
  lacks Full Disk Access) rather than our sandbox, so rerun this check if Workbench ever gets
  Full Disk Access.
- `gh` in agent shells is the plain binary (the plugin function isn't loaded). No `gh` login
  in the Keychain. `GITHUB_TOKEN` is the RMI read token, and works with `curl`.
- **Found:** `gh` itself fails in the Claude sandbox with `x509: OSStatus -26276` (Go asks
  macOS's trust service to check certificates, and the sandbox blocks it). `SSL_CERT_FILE`
  doesn't help. Agents can use `curl` with the token or `bench pr` instead. Not caused by
  Phase 2. Codex not checked yet.
- **Alex's side (same day):** plaintext `~/.ssh/id_ed25519` deleted; `ssh -T` still works
  through 1Password with Touch ID. A signed empty commit on stitchmas2 shows **Verified**;
  one prompt for the signature and one for the push. Remaining: plaintext credential sweep
  (deferred).
- **Same check in live stitchmas sessions:** Claude (auto mode) and Codex both: `~/.ssh`
  hidden, both SSH agent sockets "Operation not permitted", no DNS for ssh, `op` finds no
  account, `gh` is the plain binary, `GITHUB_TOKEN` is the RMI read token (authenticated rate
  limit 5000; `RMI/stitch` is public, so a 200 there proves nothing alone). Claude's auto-mode
  check also refused the 1Password socket and `op plugin run` outright. `gh` works under
  Codex (its proxy path doesn't hit the trust-service block) and fails under Claude
  (`OSStatus -26276`).

## New bench commands (2026-12-24)

Allowed out of the sandbox for Claude: `shortcuts`, `stop`, `artifact`, `resume`, `remove`
(Workbench refuses when work is uncommitted or unpushed), `schedule list`. Left sandboxed,
so they fail:
- `schedule` (create/run/resume): keeps starting agents unattended; persistence for a
  prompt-injected agent. Alex creates automations.
- `add`: the Codex generator grants `.git` write to every Workbench project.
- `base`: an agent could hide its own changes from the review diff.
- `icon`: Workbench copies any file into the project outside the sandbox; a file-read escape
  unless it only accepts images (untested).
- `tailscale-port`, `rename`, `pin`, `unpin`: no agent use.
For the Workbench fork's app-side policy: `icon` and `base` belong with `run` as blocked
for agent tabs.

## Phase 3 design (2026-12-24)

- **Option A, agent-run:** `agent-token` (agents/bin, linked into ~/.local/bin) reads the App
  key from 1Password (`op read`, Touch ID; `op signout` afterwards so each run asks), signs
  a JWT with openssl, and creates an installation token for named AlexAxthelm repos with
  contents + pull_requests write (no workflows). Saved per repo under
  `~/.local/state/agent-tokens/AlexAxthelm/` (0600). Claude agents run it via
  `excludedCommands` (needs Workbench Full Disk Access for `op`); Codex asks Alex.
- **Agent git:** `credential.https://github.com.helper` reset, then `agent`
  (git-credential-agent, per repo path, refuses expired tokens); AlexAxthelm SSH remotes
  rewritten to HTTPS; `GIT_TERMINAL_PROMPT=0`. RMI stays on SSH, which agents can't reach.
- Rejected: a login helper (not tied to anything), a Workbench feature (Alex won't maintain a
  fork), a Claude hook (Claude only).
- **Open:** work-repo pushes by agents via Alex's SSH key (the earlier plan) are not possible
  now that agents can't reach 1Password. Parked until personal-repo publishing works (Alex,
  2026-12-25); AGENTS.md now says to tell Alex when a work branch is ready.

## Phase 3 pilot (2026-12-25, stitchmas-2026)

- Alex ran `agent-token stitchmas-2026` in his terminal: Touch ID, one-hour token.
- The Codex agent (stitchmas2) pushed `583884c6 -> e16ac154` (Alex's signed Trigger CI commit);
  GitHub's activity log shows the push by `alexaxthelm-agent[bot]`.
- It opened draft PR #1 through the API: author `alexaxthelm-agent[bot]`, 3 commits (the bot's
  unsigned commit, Alex's two Verified ones).
- Noise: `-u` / `push.autoSetupRemote` tried to write `.git/config` after a good push; fixed
  by turning autoSetupRemote off for agents and `git push origin HEAD` in AGENTS.md.
- Still to check: a Claude agent running `agent-token` itself (Touch ID prompt from Workbench),
  an expired token, RMI refused. Squash-merge: not a concern (Alex doesn't squash).
- PR #1 merged by Alex.
- **Workflow changes:** the bot token can't touch `.github/workflows`, on purpose. When an
  agent's branch changes workflows, Alex pushes it himself (decided 2026-12-25, for
  ci/github-pages). If it becomes common, a `--workflows` flag is the likely route, but the
  1Password prompt doesn't name items (see below), so a second item would only show up as
  a second prompt, not a named one.
- **Claude agent ran `agent-token` itself (feat/more-festive):** 1Password showed "Allow
  bench-session-<id> to get CLI access" (account Axthelm Family), Alex approved with Touch
  ID, and the agent created the branch, pushed and opened PR #2 (ready for review, as Alex
  asked): author `alexaxthelm-agent[bot]`, 3 unsigned bot commits; GitHub records the branch
  creation by the bot. The prompt names the requesting session, not the item or the token's
  scope.
- **Merging:** Alex told the more-festive agent it could merge PR #2; it refused, citing
  AGENTS.md. The token itself could merge (contents + pull_requests write), so "never merge"
  rests on instructions. To enforce it on a repo: a ruleset on main requiring one approving
  review, with Alex allowed to bypass. Not set up on stitchmas-2026 (Alex, 2026-12-25).
- **Self-test (dry runs and read-only API calls; nothing pushed):** valid token: dry-run push
  accepted; expired or missing token: the helper says "ask Alex to run agent-token" and git
  fails without prompting; RMI over SSH: no access (agents can't reach SSH); RMI over HTTPS:
  no credentials, fails; `agent-token RMI/stitch`: refused; the token reaches exactly one
  repo (AlexAxthelm/stitchmas-2026); creating a ref on RMI/stitch with it: 403. Not tested:
  GitHub refusing a workflow-file push (needs a real push).

## Credentials cleanup (2026-12-25)

- `.netrc` and `.Renviron` don't exist. No secret-like strings in agent-readable config,
  history or the tracked repo (`R/Renviron.example` holds a placeholder).
- The login keychain is now unreachable from the sandbox ("Operation not permitted"), thanks
  to the `~/Library` deny; Chrome's data likewise.
- Only `GITHUB_TOKEN` (RMI read, intended) among Alex's secrets in agent environments.
- Denied `~/.zsh_history` and `~/.claude.json` to agents.
- acli removed (Jira MCP replaces it): token revoked, `brew uninstall`, config deleted.
- Docker: `docker *` narrowed; push, login and buildx stay sandboxed. Left: `docker compose
  push`, `docker build --push`, and `docker run -v` reading anything Docker Desktop shares.
  Recommended: Docker Desktop file sharing limited to `~/Documents/AlexAxthelm` and
  `~/Documents/SPD` instead of `/Users`. **Done and checked:** mounting `~/.config` is
  refused ("mounts denied ... not shared"), mounting a stitchmas folder works, `docker push`
  runs sandboxed and fails (no Docker socket, no config).

## Open questions

- **Workbench and Full Disk Access (revisit later):** without it, `op` can't reach the app.
  (Correction, from Workbench's source: the Push/Commit/PR buttons don't run git. They type
  a prompt into the project's agent tab, so a push from the button is an *agent* push and
  fails in the sandbox like any other until Phase 3. FDA doesn't change that.) Kept off for now: with it, only the sandboxes would stand between
  agents and 1Password, and `bench open`/`page` would reach TCC-protected folders. If it is
  turned on: first deny 1Password's group container to agents, then rerun the credential
  check in Claude and Codex.
  **Decided 2026-12-24: turn it on.** Deny list extended first (Group Containers, which
  holds 1Password's socket and Office data, plus Containers, Messages, Mail, Safari,
  Cookies). Then FDA, then the credential check plus "can't read ~/Library/Messages".
  **Check with FDA on (same day):** the six denied folders, `~/.ssh`, both SSH agent sockets
  and `op` stayed blocked. But other protected data became readable to sandboxed commands:
  AddressBook, CallHistoryDB, Reminders, Knowledge, Biome, Suggestions, Accounts,
  IdentityServices, HomeKit, Photos library, Keychains folder (directory listing only; nothing
  inside was read). A per-folder deny list can't keep up, so all of `~/Library` is denied,
  with read carve-outs for tool folders: Caches, Developer, Fonts, Python, R. The Codex
  generator copies `allowRead` as `"read"` entries.
  **Rechecked after the Library deny:** my session, Claude (stitchmas) and Codex
  (stitchmas2) all show the protected folders, Preferences, Keychains, Chrome data, the
  1Password socket and `op` blocked; Caches readable. stitchmas tests (561 under Claude,
  556 under Codex) and build pass. The Photos library (`~/Pictures`) was still readable;
  denied separately. Claude's auto-mode check also refused the 1Password socket probe.
- **Phase 3 key custody:** the App private key must be reachable by the token minter but not
  by agents. 1Password via `op` needs Workbench Full Disk Access when the minter runs under
  Workbench (hooks included); the Keychain is readable from Claude's sandbox. Decide this
  first.

- Codex's validated profile: `/private/tmp/codex-agent-policy.8JoVWC/validated-agent-worktree.toml`
  (equivalent to the tested inline overrides; loading it from a config file is untested).
- Alex's own `gh`: 1Password shell plugin (Touch ID) vs plain `gh auth login`. The Keychain
  was readable from the sandbox in testing, so test whether an agent can pull a stored `gh`
  login before choosing.
- Workbench's own PR lookups need a GitHub credential that is visible to the app, not to agent
  shells. That is unresolved.

## Live testing findings (from 2026-12-22)

- **`bench` fails in the Claude sandbox.** The bench CLI writes request files to
  `~/Library/Application Support/Bench/requests/`, which the sandbox refuses ("Operation not
  permitted"). Fix: `sandbox.excludedCommands: ["bench *"]`, so `bench` runs outside the
  sandbox. It is Workbench's own CLI, and the worst it can do is start or message agents.
  Codex probably needs a matching write entry in the generated profile; not yet confirmed.
  Confirmed live: the exclusion matches **plain** `bench ...` commands only. With a pipe,
  a redirect (`< brief.md`) or command substitution (`"$(cat f)"`) in the command, it runs
  sandboxed and fails. Pass prompts as one literal argument.
- **Local ports** (`allowLocalBinding`) and **docker** (`excludedCommands`) were added after
  the first stitchmas run: Vite failed with `listen EPERM`, and docker compose couldn't reach
  the socket.
- **Codex: confirmed** that config loads before the SessionStart hook, so the first session in a
  new worktree can't commit until restarted. Testing a grant for `C/worktrees` given in advance.
- **Codex: network is off** in the profile (`:workspace` default), so npm installs and tests
  failed. Plan: enable it with Claude's `allowedDomains` as the single source, read by the
  generator.
- **`**/.claude/.cc-writes/` appeared in `git/ignore`,** probably added by Claude Code itself.
  Harmless; Alex's call whether to commit it.
- **Codex tests (0.179.0, run by Alex outside any sandbox):**
  - **Pre-granting `<C>/worktrees` = write does NOT work.** A worktree created later still can't
    write its own `index.lock`, because the built-in protection of the workspace's own `.git`
    wins. So the first Codex session in a new worktree needs a restart. Shared config, hooks
    and `config.worktree` stayed denied.
  - **Network:** a `[permissions.<p>.network.domains]` table (`"host" = "allow"`) parses, but a
    list form is rejected. With `enabled = true`, `example.com` was still reachable, so the
    allowlist wasn't enforced in the default mode. `allow_local_binding = true` works. The
    binary has `network.mode` = `limited` | `full`; testing whether `limited` enforces domains
    (codex-tests-2.sh).
  - **Round 2:** `mode = "limited"` / `"full"` and an explicit `"example.com" = "deny"` changed
    nothing; `example.com` was reachable every time. So `codex sandbox` probably doesn't start
    the network proxy at all, and enforcement can only be checked in a real session.
  - **Decision (Alex):** accept one restart per new Codex worktree. A Workbench pre-launch hook
    is the fallback if that gets annoying.
  - The generator now turns the network on with local binding, and copies `allowedDomains` and
    `denyRead` from Claude's settings (single source). To check in a real Codex session:
    `curl -sI https://example.com` should fail if the allowlist is enforced.
  - **Round 3 (codex-tests-3.sh):** the domain list is enforced only with
    `[features] network_proxy = true`. With it on, allowed hosts work, `example.com` is
    blocked, and no domains at all means everything is blocked. Without
    `allow_local_binding = true`, binding a local port fails. The proxy sets `http_proxy`,
    `NO_PROXY` (localhost and private ranges), npm, pip, Docker and Bundler variables. The
    generator now writes the feature flag. It leaves a `[features]` table that's already
    outside the managed section alone, and warns if that table lacks the flag.
  - **Live check (stitchmas2, after one restart):** npm registry and GitHub 200; `example.com`
    403 `x-proxy-error: blocked-by-allowlist`; `npm ci`, `npm test` (556 passed) and
    `npm run build` pass; a dev server on 127.0.0.1:3001 answers. Codex now matches Claude:
    allowlisted network, local ports, npm cache.
