# 14. Deduplicate quality per episode (best fidelity, union coverage)

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

A show may exist in more than one fidelity (Baccano, Danger 5, Read or Die, Twin
Peaks), and with the resolution rule of
[ADR-0011](0011-fidelity-folder-default-with-override.md), fidelity can vary
*within* a show down to a single episode.

## Decision

Dedup is resolved at **episode** granularity: for each episode, the highest
resolved fidelity available across all of the show's discs wins; the service holds
the **union** of episodes, each at its best source. A disc is kept if it is the
best source for at least one episode.

This subsumes a whole-show rule (if HD covers everything, every episode resolves to
HD and the SD discs drop out: same outcome) while also handling the cases
whole-show couldn't: a partial UHD re-release (some episodes upgrade, the rest stay
HD, **no gaps**), and the "natural duplicate" where a later UHD package re-includes
a special you already have at UHD (same episode, same fidelity, in two discs →
keep one).

## Consequences

More precise than whole-show, and it enables fidelity **upgrades over time** (drop
in higher-fidelity volumes, re-run, only the improved episodes re-rip). The cost is
that the resolver must compare *resolved* served fidelity to *resolved* disc
fidelity per episode, which is exactly what the one resolution rule makes possible.
The auto-upgrade workflow itself (M7) is deferred; see
[ADR-0017](0017-serving-skip-by-range-existence.md).

Same-fidelity overlaps are **never** dropped, since they may be distinct content;
they're flagged as `episode-collision` instead
([ADR-0021](0021-diagnostics-report-problems.md)).
