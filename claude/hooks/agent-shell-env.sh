#!/bin/sh
# Claude Code SessionStart hook: environment for the agent's shell commands only.
#
# Settings "env" reaches Claude Code itself, so hooks and MCP servers (which run outside the
# sandbox, as Alex) inherit it. Variables that should apply only to the sandboxed Bash tool
# go in $CLAUDE_ENV_FILE instead, which only the Bash tool loads.
# - npm_config_cache: agents get their own npm cache, writable to them. Alex's ~/.npm stays
#   read-only to agents, and his npx and MCP servers keep using it (an agent could otherwise
#   plant code in a cached npx package that then runs as Alex).
# If this doesn't run, agents' npm falls back to ~/.npm and fails to write: fails closed.
# See docs/agents/internals.md.
[ -n "${CLAUDE_ENV_FILE:-}" ] || exit 0
printf 'export npm_config_cache="%s"\n' "$HOME/.cache/agent-npm" >> "$CLAUDE_ENV_FILE"
exit 0
