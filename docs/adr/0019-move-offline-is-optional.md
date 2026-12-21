# 19. Move-offline is optional, not the mechanism

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

Finished box sets and the Movies input were moved to offline storage once
processed.

## Decision

For Television, the range-based serving-skip
([ADR-0017](0017-serving-skip-by-range-existence.md)) already guarantees "don't
redo," so moving discs offline is belt-and-suspenders, not required for
correctness.

## Consequences

You may leave finished discs in place and rely on the skip, or move them offline to
shrink the working set; either works.
