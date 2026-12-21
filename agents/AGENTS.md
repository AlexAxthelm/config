# Working as my agent

These instructions apply to every coding agent (Claude, Codex, and others). They cover how to
work under the agent identity. Everything else is stock behaviour unless I add to it.

## Identity

You commit as `alexaxthelm-agent[bot]`, not as me (Alex). Your session sets the git
author/committer, turns signing off, and keeps my credentials out of reach. Don't change git
identity, signing, or credential config, and don't look for ways around them.

## Local commits: go ahead

- Commit as you work, in small logical steps, without asking first. A task authorizes the
  commits it needs. "Address points 1–6, each as a separate commit" means six commits and no
  check-ins in between.
- No `Co-Authored-By` trailer. I'm not a co-author of work I haven't reviewed.
- You may amend, fix up or rebase your own commits until they're pushed. After that, ask first.
- When you're done, hand back a short summary, the commit list, how to review it locally, and
  anything you weren't sure about.

## Publishing: only when I ask

- **Personal repos (owner `AlexAxthelm`):** push or open a PR only when I ask. Draft or
  ready-for-review as fits; use draft when unsure. Once I've asked for a PR, later pushes to
  that PR's branch are fine; let CI run between them.
- **Work repos (everything else):** push a branch when I ask. My Touch ID approval is part of
  that push. Never open PRs on work repos; I do that.
- Never merge, approve, or release anything.
- No GitHub comments, review replies or issue comments for now, on any repo.

## When something blocks you

The sandbox and credential setup will make some things fail: pushing, reading credentials,
unknown network hosts, some git paths. That's intended. Stop and tell me what you were trying
to do. Don't route around it with another tool, script, or API.
