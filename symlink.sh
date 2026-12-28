#! /bin/sh
# create symlinks for applications that don't support XDG_CONFIG_HOME.
#
# Run it from ~/.config (the live worktree), not ~/Documents/AlexAxthelm/config: it links
# files from the folder it's run in. Safe to rerun.

ln -sfn $PWD/cspell/cSpell.json $HOME/.cspell.json
ln -sfn $PWD/finicky/finicky.js $HOME/.finicky.js
ln -sfn $PWD/shell/zsh/zshrc $HOME/.zshrc
# zshenv is the bootstrap (sets XDG_CONFIG_HOME); -f so a manual copy is replaced.
ln -sf $PWD/shell/zsh/zshenv $HOME/.zshenv

# Coding agents: shared policy + Codex adapter (docs/agents/internals.md).
# Claude reads ~/.config/claude directly. Codex wants files in ~/.codex.
mkdir -p $HOME/.codex
ln -sfn $PWD/agents/AGENTS.md $HOME/.codex/AGENTS.md
ln -sfn $PWD/codex/hooks.json $HOME/.codex/hooks.json

# Workbench's other Claude accounts keep their own config folder (Personal:
# ~/.claude-personal-2, see ~/Library/Application Support/Bench/claude-accounts.json).
# Share settings and instructions so every account gets the sandbox and bot identity.
for d in $HOME/.claude-personal-2; do
  [ -d "$d" ] || continue
  ln -sfn $PWD/claude/settings.json "$d/settings.json"
  ln -sfn $PWD/claude/CLAUDE.md "$d/CLAUDE.md"
done

# Agent publishing helpers (Phase 3): agent-token mints the bot's short-lived GitHub token;
# git-credential-agent hands it to git in agent sessions; agent-safe runs a vetted subset
# of bench for Claude agents.
mkdir -p $HOME/.local/bin
for f in agent-token git-credential-agent agent-safe; do
  # Always the live ~/.config, which agents can't write; never a worktree copy.
  ln -sfn "${XDG_CONFIG_HOME:-$HOME/.config}/agents/bin/$f" "$HOME/.local/bin/$f"
done
