# 21. Do the work you can; report the problems you can't

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

Because classification rides on naming
([ADR-0002](0002-classify-discs-by-name.md)), a mis-named disc used to be
*silently* dropped or mishandled; the `Network (1976)` Blu-ray with no quality
marker was never queued.

## Decision

The script does all the work it can (discover, dedup, rip) and accumulates a
**problems list**, one record per disc that needs human attention, which it
**reports at the end** (and in `--dry-run`). The user fixes the disc (rename it,
add a marker, add a range) and re-runs.

**Mechanism.** A lightweight `Problem` record (`path`, `kind`, `detail`)
accumulated through the phases (mostly `discover`) and printed as a grouped report.
It's the inverse of the happy path: the happy path returns `Disc`s, the problems
list returns everything that *couldn't* become a clean `Disc`.

**Catalogue:**

- **`unresolved-fidelity`**: a `BDMV` folder (or any disc) with no quality marker
  and no folder default, so it can't be classified. Movies and Television both.
- **`unparsable-span`**: a Television disc whose name has no valid
  `SxxEyy[-Ezz]` range. It still rips (safe), but it can't take part in the
  range-existence serving-skip, so it would always re-rip; the user needs to add a
  range (`MAD_MEN_S1_D1`, `Agent Carter … (Disc 1)`, the `Ga Rei Zero E01E01`
  typo).
- **`redundant-marker`**: a per-disc quality marker matching the folder default.
  Cosmetic only; a low-severity hint, not an error.
- **`episode-collision`**: two same-fidelity discs in one show share episode
  numbers. Dedup keeps both (dropping one could lose distinct content), so this is
  surfaced rather than acted on. The report has caught three distinct causes:
  - *Misfiling*: distinct shows in one folder (`Read or Die (HD)` held an OVA
    *and* the Television series; `Disneyland (SD)` held two series). Fix: separate
    folders.
  - *Boundary typos*: adjacent discs with off-by-one ranges
    (`Battlestar Galactica` `S02E06-E10` / `S02E10-E13` both claim `E10`). Fix:
    make ranges gap-free.
  - *Audio editions*: the same discs in two audio formats
    (`Ghost in the Shell - Stand Alone Complex` `(Dolby)` / `(DTS)`). Not an
    error; the model has no audio dimension, so both are kept and flagged. Decide
    per show whether to rip both or pick one.
- *(future, M7)* **`upgrade-available`**: an episode served below a disc's
  resolved fidelity.

## Consequences

A tiny amount of plumbing (a problems collector threaded through the phases) buys
a script that's honest about its blind spots instead of quietly losing discs. The
report is only as useful as its `detail` messages, so each `kind` says *what* is
wrong and *how to fix it*.
