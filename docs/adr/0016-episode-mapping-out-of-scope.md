# 16. Episode mapping is out of scope (a human job)

- **Status:** Superseded by [ADR-0022](0022-identify-episodes-by-corroborating-evidence.md)
- **Date:** 2026-06-23

## Context

`makemkvcon all` emits `title00.mkv, title01.mkv …` in disc order. Deciding *which
ripped title is which episode* (`title03 → S01E06`) needs heuristics, and no
canonical online source records disc title order.

## Decision

The script will not attempt it. It stops at "rip the disc's titles into a folder";
you map and rename episodes downstream.

## Consequences

Crucially, this is **independent** of the serving-skip
([ADR-0017](0017-serving-skip-by-range-existence.md)), which needs only the set of
episodes on a disc, not which file holds which.

Superseded because "no single source is reliable" was treated as "don't attempt
it." Several imperfect signals that corroborate one another can propose a mapping
for a human to confirm; see ADR-0022.
