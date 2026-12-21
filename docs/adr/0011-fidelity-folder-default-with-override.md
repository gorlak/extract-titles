# 11. Fidelity = show-folder default + optional per-item override

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

A show has many discs, so marking the folder once is far less to maintain than
marking every disc. But a show *can* legitimately mix fidelity (e.g. Twin Peaks
ships the international pilot in UHD inside an otherwise-HD set), so the folder
marker can't be absolute.

## Decision

The folder marker is a **default**, not an absolute. One rule resolves fidelity
everywhere: discs *and* service files, Television *and* movies:

> **Resolved fidelity** = the entry's own `(UHD|HD|SD)` marker if present; **else**
> the enclosing show-folder's marker; **else** a fidelity error
> ([ADR-0021](0021-diagnostics-report-problems.md) flags it).

So `Twin Peaks (HD)/Twin Peaks S01E04-E08` inherits HD (clean name), while
`Twin Peaks (HD)/Twin Peaks S00E01 (UHD)` overrides to UHD. A movie has no folder,
so its marker is always on the file: the same rule, degenerate case
([ADR-0003](0003-quality-marker-on-disc-entry.md)).

## Consequences

The common single-fidelity show keeps clean, unmarked names (no per-file clutter,
**no library renaming**), while exceptions, better *or* worse than the default,
are expressed inline and **only where reality diverges**. Once parsed into a
`Disc` record's resolved `quality` field, nothing downstream cares where the
marker came from.

Costs: a marker matching the folder default is redundant (harmless; reported as a
cosmetic `redundant-marker` hint, not an error), and a show that drifts mostly-UHD
eventually wants a manual "promote the default" pass (rename the folder, drop the
now-majority overrides): an optimization, never required for correctness.
