# 4. One winner per movie, deduplicated UHD > HD > SD

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

The same film often exists as DVD, Blu-ray, and UHD.

## Decision

The title key is the name with the quality marker (and `(Criterion Collection)`,
[ADR-0006](0006-normalize-criterion-collection.md)) stripped, so all formats
collapse to one key; the highest-quality copy wins.

## Consequences

You rip each movie once, at best quality, automatically. The assumption baked in is
that you *only ever* want the top format: there's no way to keep, say, both a
theatrical SD and a UHD of the same title under this scheme except by
differentiating their names (which is what edition markers do).
