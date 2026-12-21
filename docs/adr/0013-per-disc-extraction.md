# 13. Per-disc extraction, no dedup-collapse

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

Every disc of a show must be ripped; discs are not alternates of each other.

## Decision

Each Television disc extracts to `<extract_dir>/<Show (Q)>/<disc-name>/`.

## Consequences

Straightforward, but the per-title movie dedup must be bypassed for Television.
Dedup applies only *across fidelities of the same episodes*
([ADR-0014](0014-per-episode-dedup.md)).
