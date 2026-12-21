# 3. Quality marker `(UHD)` / `(HD)` / `(SD)` on the disc entry

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

The script needs each disc's fidelity both to classify it and to deduplicate the
same film across formats, and by [ADR-0002](0002-classify-discs-by-name.md) it may
only learn that from the name.

## Decision

The marker is the single source of truth for a movie disc's fidelity, placed
directly on the disc folder or `.iso`. It drives both classification and the key
used for cross-format dedup.

## Consequences

Explicit and self-documenting per disc. The cost is one marker per disc to
maintain. (Television makes the opposite choice: see
[ADR-0011](0011-fidelity-folder-default-with-override.md).)
