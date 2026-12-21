#! /bin/sh
# create symlinks for applications that don't support XDG_CONFIG_HOME.
#
# This script is meant to be run from the root of the dotfiles repository.

ln -s $PWD/cspell/cSpell.json $HOME/.cspell.json
ln -s $PWD/finicky/finicky.js $HOME/.finicky.js
ln -s $PWD/shell/zsh/zshrc $HOME/.zshrc
# zshenv is the bootstrap (sets XDG_CONFIG_HOME); -f so a manual copy is replaced.
ln -sf $PWD/shell/zsh/zshenv $HOME/.zshenv

# Coding agents: shared policy + Codex adapter (docs/agent-workflow/plan.md).
# Claude reads ~/.config/claude directly. Codex wants files in ~/.codex.
mkdir -p $HOME/.codex
ln -sfn $PWD/agents/AGENTS.md $HOME/.codex/AGENTS.md
ln -sfn $PWD/codex/hooks.json $HOME/.codex/hooks.json
