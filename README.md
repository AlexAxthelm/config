# Alex Axthelm's config files

This repo is used as `$XDG_CONFIG_HOME` (`~/.config`).

## Layout

`~/.config` is a git **worktree** (on `main`) of the repo at
`~/Documents/AlexAxthelm/config`. That folder holds the git data, sits detached, and is
otherwise unused; it's the project Workbench knows. Keeping the git data outside `~/.config`
lets coding agents be denied writing to all of `~/.config` while still committing in their
own worktrees (see [docs/agents/internals.md](docs/agents/internals.md), invariant 6).

- Bring in a branch: `git -C ~/.config merge --ff-only <branch>`.
- New machine: see [MIGRATION.md](MIGRATION.md) §B and, for the coding agents,
  [docs/agents/README.md](docs/agents/README.md#setting-up-a-new-machine).
