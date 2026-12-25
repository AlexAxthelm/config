# Global instructions

@~/.config/agents/AGENTS.md

## Sandbox

- Run Workbench's `bench` as `agent-safe bench ...` (for example
  `agent-safe bench send <agent> "message"`). Plain `bench` fails in the sandbox.
  `agent-safe` allows the everyday subcommands and refuses the rest (`run`, `schedule` other
  than `list`, `add`, `base`, `icon`, `agent --base`). `open` takes only files in your worktree
  and `http://localhost` pages.
- A few commands run outside the sandbox: `agent-safe`, `agent-token`, and most `docker`
  commands (not `push`, `login` or `buildx`). That only applies
  when the command is plain: nothing piped in or out, no redirects, no `$(...)`, and no
  `VAR=value` in front. Otherwise the command runs sandboxed and fails with "Operation not
  permitted".
- To pass variables, put them in a file under `$TMPDIR` and point the tool at it (for
  example `docker compose --env-file <file> ...`). Pass `bench` messages and prompts as
  one quoted argument, not on standard input.

## Config Path

- My Claude config root is `~/.config/claude/`, **not** `~/.claude`. The
  `~/.claude` directory may exist but is empty and unused — never read from or
  write to it.
- Key locations under `~/.config/claude/`: `settings.json` (+ `policy-limits.json`,
  `remote-settings.json`), `skills/`, `hooks/`, `projects/`, `plans/`, `sessions/`.
- When writing a path into a skill, script, hook, or settings file, always use
  `~/.config/claude/…` (or `$XDG_CONFIG_HOME/claude/…`). Never hardcode `~/.claude`
  — a wrong path there fails silently instead of erroring, which is hard to debug.
