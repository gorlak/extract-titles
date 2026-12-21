# 7. Idempotent, incremental re-runs

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

The library grows over time. The workflow should be: drop more disc folders into
the library, re-run, and only the *new* titles rip.

## Decision

A movie is skipped if it is already extracted (`<extract_dir>/<name>`) or already
served (`<name>.mkv` in one of the `movie_service_dirs` folders).

## Consequences

Re-runs are cheap and safe to repeat. The serving check couples the script to the
service-side naming convention (`<disc basename>.mkv`). Television follows the same
principle at disc granularity
([ADR-0018](0018-television-reruns-at-disc-granularity.md)).
