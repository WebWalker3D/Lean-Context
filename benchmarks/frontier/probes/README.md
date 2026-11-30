# Host output-path probes (2026-11-30)

These probes establish what the model actually receives from a Bash command.
Their results are recorded in docs/FRONTIER_CONCLUSION.md.

Claude Code 2.1.332: these probes are hooks. Put each one in a throwaway project's `.claude/settings.json`, and run
`claude -p ... --setting-sources project,local --permission-mode dontAsk --allowedTools Bash --output-format stream-json --verbose`.
Remove `CLAUDECODE` and `CLAUDE_CODE_*` from the environment first.

- `hook_log.py LOGFILE`: register under `PostToolUse` and `PostToolUseFailure`
  (matcher `^Bash$`). It records which event fires and the payload shape.
- `hook_replace_failure.py`: `PostToolUseFailure` hook that returns an `updatedToolOutput`.
  Ask the model to quote its tool result verbatim.
- `hook_replace_success.py`: `PostToolUse` hook that replaces stdout containing
  `SUCCESS-MARK`.

To measure the size cap, run a failing command that prints N lines of 72 characters:

    python3 -c "import sys; [print('line %06d ' % i + 'x'*60) for i in range(N)]; print('END-MARK'); sys.exit(1)"

Compare the `tool_result` content length in the stream with the raw output size.

Codex CLI 0.172.0 has no hook layer, so there the command above is the probe itself. Run it with
`codex exec --json --ephemeral --ignore-user-config ... < /dev/null`, without the stdin redirect it hangs.
Use N = 0, 50, 400, 1000, 2500 and 5000. Compare `turn.completed` input tokens against N = 0, and ask
the model which line ranges it can see and to quote any truncation notice.
