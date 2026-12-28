#! /bin/sh
# create symlinks for applications that don't support XDG_CONFIG_HOME.
#
# Always links files from the live ~/.config worktree, wherever it's run from: links into a
# clone or an agent worktree would let agents edit hooks and settings that run outside their
# sandbox. Safe to rerun.

cfg=$(cd "$HOME/.config" 2>/dev/null && pwd -P)
if [ -z "$cfg" ] || [ ! -f "$cfg/symlink.sh" ] || [ ! -f "$cfg/.git" ]; then
  echo "symlink.sh: $HOME/.config isn't the live worktree yet (see MIGRATION.md); nothing linked." >&2
  exit 1
fi

ln -sfn $cfg/cspell/cSpell.json $HOME/.cspell.json
ln -sfn $cfg/finicky/finicky.js $HOME/.finicky.js
ln -sfn $cfg/shell/zsh/zshrc $HOME/.zshrc
# zshenv is the bootstrap (sets XDG_CONFIG_HOME); -f so a manual copy is replaced.
ln -sf $cfg/shell/zsh/zshenv $HOME/.zshenv

# Coding agents: shared policy + Codex adapter (docs/agents/internals.md).
# Claude reads ~/.config/claude directly. Codex wants files in ~/.codex.
mkdir -p $HOME/.codex
ln -sfn $cfg/agents/AGENTS.md $HOME/.codex/AGENTS.md
ln -sfn $cfg/codex/hooks.json $HOME/.codex/hooks.json

# Workbench's other Claude accounts keep their own config folder (Personal:
# ~/.claude-personal-2, see ~/Library/Application Support/Bench/claude-accounts.json).
# Share settings and instructions so every account gets the sandbox and bot identity.
for d in $HOME/.claude-personal-2; do
  [ -d "$d" ] || continue
  ln -sfn $cfg/claude/settings.json "$d/settings.json"
  ln -sfn $cfg/claude/CLAUDE.md "$d/CLAUDE.md"
done

# Agent publishing helpers (Phase 3): agent-token mints the bot's short-lived GitHub token;
# git-credential-agent hands it to git in agent sessions; agent-safe runs a vetted subset
# of bench for Claude agents.
mkdir -p $HOME/.local/bin
for f in agent-token git-credential-agent agent-safe; do
  ln -sfn "$cfg/agents/bin/$f" "$HOME/.local/bin/$f"
done
