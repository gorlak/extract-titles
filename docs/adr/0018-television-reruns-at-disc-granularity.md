# 18. Idempotent, incremental Television re-runs at disc granularity

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

The Television workflow must mirror movies
([ADR-0007](0007-idempotent-incremental-reruns.md)): drop more seasons or discs
into a show folder, re-run, and only the new discs rip.

## Decision

Two per-disc checks: already extracted (`<extract_dir>/<Show (Q)>/<disc-name>`
exists) and already served (range existence,
[ADR-0017](0017-serving-skip-by-range-existence.md)).

## Consequences

Re-runs against a live, growing show folder stay cheap. Because the skip is
per-disc, episode-level dedup ([ADR-0014](0014-per-episode-dedup.md)) must be
stable across re-runs: dropping in a lower-fidelity disc for episodes already
served at higher fidelity correctly does nothing, while dropping in a
*higher*-fidelity disc would re-rip just those episodes (the M7 upgrade path).
