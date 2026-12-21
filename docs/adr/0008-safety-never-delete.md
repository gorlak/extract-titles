# 8. Safety: never delete; extract to `.temp` then rename; preview with `--dry-run`

- **Status:** Accepted; amended 2026-06-23 (M2)
- **Date:** 2026-06-23

> **Amendment.** The original decision gated extraction behind a `do_it` flag in
> the source that defaulted to off, so the script was dry-run by default and you
> edited the source to run it. M2 replaced it with a `--dry-run` / `-n` CLI flag:
> the default is now to **extract**, and `--dry-run` previews.

## Context

Rips are long, and an interrupted one can leave a partial output that looks
complete. The disc library and the served library are irreplaceable.

## Decision

The script writes to `<out>.temp` and only renames to the final name after
`makemkvcon` succeeds, so an interrupted rip never looks complete. It refuses to
re-extract if a `.temp` exists, and never deletes anything. `--dry-run` shows what
would be extracted without running `makemkvcon`.

## Consequences

Hard to corrupt the library or lose data. The cost is manual cleanup of stale
`.temp` folders.
