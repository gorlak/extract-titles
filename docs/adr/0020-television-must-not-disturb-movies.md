# 20. Television support must not disturb the movie path

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

The movie pipeline is locked by the golden regression test (149/255/145 → 403
winners, "Nothing to do!").

## Decision

Television is added as a separate path. Behavior-preserving refactors of shared
code must keep the golden test green.

## Consequences

Additivity is guaranteed by the discriminator
([ADR-0010](0010-show-is-a-separate-extraction-unit.md)): movie entries never
enter the Television path (a movie's marker sits on a thing that *is* a disc), so
the golden test stays green by construction. Television fixtures and tests are
written alongside the Television implementation, not before.
