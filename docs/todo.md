# TODO

## Up next

### Television episode identification (ADR-0022)

Propose which ripped title is which episode, from several signals that must agree
(duration and disc order, subtitles, title cards, synopsis matching), for a human
to confirm. TMDB is the reference source; reports a disc whose range doesn't fit
TMDB's season. See
[ADR-0022](adr/0022-identify-episodes-by-corroborating-evidence.md) for the
design and its open questions. Needs a first real Television rip to check that
durations separate episodes from extras on these discs.

### Television disc-name cleanup

Discs without an `SxxEyy-Ezz` range always re-rip and are reported as
`unparsable-span`; episode identification also relies on the range. The renames
are listed in `secrets/CLEANUP.local.md` (a personal worklist, not committed). Also review the `episode-collision` reports
(misfiled shows, boundary typos such as Battlestar Galactica's `E10`, and audio
editions).

### Synthesize `(SD)` for an unmarked `.iso` (movies)

Every `.iso` is a DVD and therefore SD, so the script shouldn't require the
`(SD)` marker. Today a marker-less `.iso` is still classified as SD, but keyed
without the marker, so it can mis-deduplicate, and the serving check looks for
`<name>.mkv` instead of `<name> (SD).mkv`, so it's needlessly re-ripped. In the
`.iso` branch of `_classify()`, treat a marker-less `.iso` as `(SD)`: key and name
the title as `<title> (SD)` regardless. When implemented, add a test that serves
an unmarked `.iso` under its `<name> (SD).mkv` form and expects "Nothing to do!".

Defensive only: all 205 `.iso` files in the current snapshot carry `(SD)`.

## Deferred

- **M7: fidelity-aware upgrades.** Re-rip an episode when a disc offers it at
  higher fidelity than it's served at (see
  [ADR-0017](adr/0017-serving-skip-by-range-existence.md)). Not needed for
  the current library: shows rarely overlap in fidelity.

## Done

- **`--dry-run` CLI flag** (M2), replacing the `do_it` source flag. The default is
  to extract.
- **Unmarked `BDMV` folders are reported** (M6) as `unresolved-fidelity` instead
  of being silently dropped.
- **Failed rips are reported** (`extract-failed`, `stale-temp`) and make the
  script exit 1; an empty `.temp` from a failed rip no longer blocks retries.
- **Movie feature naming** (ADR-0023): the ripped feature is picked by TMDB
  runtime, size, chapters and audio, and renamed to `<disc name>.mkv`.

## Notes

### Box sets

Box sets live in a **separate discs folder** that hasn't been captured as a
fixture. They're processed **once** and then moved offline, so they're not a
current concern for the script's steady-state behavior. No action needed; noted
here so the missing dirlist isn't mistaken for a gap in coverage.

### Service-dir edition naming

Service `.mkv` files use Plex/Jellyfin `{edition-...}` syntax (both understand
it) for alternate cuts, while the disc inputs use `(Director's Cut)` /
`(Extended Edition)` / `(... Version)` markers — which the script deliberately
**skips**. That's why those editions are already served but never re-extracted;
it's expected, not a bug.
