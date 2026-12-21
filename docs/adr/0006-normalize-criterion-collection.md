# 6. `(Criterion Collection)` is normalized out of the title key

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

A Criterion release and a plain release of the same film should deduplicate
together ([ADR-0004](0004-one-winner-per-movie.md)).

## Decision

` (Criterion Collection)` is stripped when forming the key (`collection_strings`).

## Consequences

Cross-edition dedup "just works" for the one collection that needed it. Extending
to other collections is a one-line list addition, but each is a hand-maintained
special case.
