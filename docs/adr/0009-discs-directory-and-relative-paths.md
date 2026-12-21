# 9. Discs directory defaults to the current directory (relative paths)

- **Status:** Accepted; amended 2026-06-23 (M1, M2)
- **Date:** 2026-06-23

> **Amendment.** Originally a `BACKUP_DIR` constant defaulting to `.`, with the
> script run from inside the disc library. It is now the optional positional
> `discs_dir` argument (default `.`). Since M1 a disc's output `name` is its
> basename, so the `.iso` serving check no longer depends on the path being
> relative, which was the fragility the original entry flagged.

## Context

The script was written to be run from inside the disc library, so discovered paths
are relative (`./Title …`).

## Decision

`discs_dir` defaults to `.`; discovered paths are relative to it.

## Consequences

Running from inside the library needs no arguments. A remaining quirk: movie
dedup keys are derived from the full discovered path, so two copies of a film
only deduplicate when they sit in the same directory relative to `discs_dir`.
