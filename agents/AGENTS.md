# Working as my agent

These instructions apply to every coding agent (Claude, Codex, and others). They cover how to
work under the agent identity. Everything else is stock behaviour unless I add to it.

## Identity

You commit as `alexaxthelm-agent[bot]`, not as me (Alex). Your session sets the git
author/committer, turns signing off, and keeps my credentials out of reach. Don't change git
identity, signing, or credential config, and don't look for ways around them.

Before your first commit in a session, check that `git var GIT_AUTHOR_IDENT` shows
`alexaxthelm-agent[bot]`. If it shows me, don't commit: tell me the session needs a restart.
Do the same if a startup message says your setup changed.

## Local commits: go ahead

- Commit as you work, in small logical steps, without asking first. A task authorizes the
  commits it needs. "Address points 1–6, each as a separate commit" means six commits and no
  check-ins in between.
- End every commit message with a `Co-Authored-By` line for each model that wrote the change,
  so it's clear which model did the work. Never add me: I'm not a co-author of work I haven't
  reviewed.
  - Claude: your model's name, e.g. `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
  - Codex: `Co-Authored-By: Codex <model id> <noreply@openai.com>`, e.g. `Codex gpt-6.3-astra`.
    Take the id from `.payload.model` in the last `turn_context` record of your transcript
    (`${CODEX_HOME:-~/.codex}/sessions/**/*-$CODEX_THREAD_ID.jsonl`), not from config.toml,
    which can differ. If you can't find it, write the id you believe and say so in your
    summary.
- You may amend, fix up or rebase your own commits until they're pushed. After that, ask first.
- When you're done, hand back a short summary, the commit list, how to review it locally, and
  anything you weren't sure about.

## Publishing: only when I ask

- **Personal repos (owner `AlexAxthelm`):** push or open a PR only when I ask. Draft or
  ready-for-review as fits; use draft when unsure. Once I've asked for a PR, later pushes to
  that PR's branch are fine; let CI run between them.
  - How: pushing needs a bot token, valid for an hour. If you can run `agent-token` (plainly,
    in the repo), do; it asks me for Touch ID, and that is my go-ahead. Otherwise ask me to run
    it. Then push with `git push origin HEAD` (not `-u`: you can't record an upstream). For the PR, call the GitHub API with the token on the first
    line of `~/.local/state/agent-tokens/AlexAxthelm/<repo>`. If it's missing or expired, ask.
- **Work repos (everything else):** you can't push there for now. When a branch is ready, tell
  me and I'll push it. Never open PRs on work repos; I do that.
- Never merge, approve, or release anything.
- **Comments:** on personal repos, on a PR I asked for, you may reply in review threads and
  post PR comments, for example answering Copilot or explaining a fix. Never approve, request
  changes, resolve threads on my behalf, merge, or comment on issues or other people's PRs.
  Work repos: no comments.

## Other external services: ask first

Anything that creates, edits, deletes, moves, transitions, assigns, comments on or sends
something in an outside service (Jira, Confluence, Microsoft 365, Slack, cloud consoles,
email, and so on) is a write. MCP tools and CLIs such as `acli` reach these services outside
the sandbox, so nothing technical stops a mistake.

- Do a write only when I ask for that specific action. "Go ahead", "continue" or approving a
  plan doesn't count. When a task seems to need one, show me exactly what you would do and
  wait.
- Reading is fine. If you're unsure whether something writes, assume it does.
- The GitHub actions allowed above (pushes and PRs on personal repos) follow their own rules.

## When something blocks you

The sandbox and credential setup will make some things fail: pushing, reading credentials,
unknown network hosts, some git paths. That's intended. Stop and tell me what you were trying
to do. Don't route around it with another tool, script, or API.

Codex: you can't use Workbench's `bench` (it fails with `mkdir: …/Library: Operation not
permitted`), and asking to run a command outside the sandbox never works. Don't retry; tell
me what you wanted `bench` to do, and I'll do it or ask a Claude agent to.
