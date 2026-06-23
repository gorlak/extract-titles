# TODO

## Up next

### Replace the `do_it` global with a `--dry-run` CLI flag

Right now extraction is gated by the module-level constant `do_it = False`, which
you have to edit in the source to actually rip. Replace it with a proper command
line flag (`argparse`, `main(argv)`), inverting the sense to a `--dry-run`
option.

**Open decision — default safety polarity:** today the default is
*preview-only*; a `--dry-run` flag implies the default becomes *execute*. That is
probably fine because rips are **non-destructive and idempotent** (the script
never deletes, refuses when a `.temp` folder exists, and skips already-extracted
/ already-served titles), so a bare run just does the right work or nothing.
Decide whether to:

- (a) execute by default, `--dry-run` to preview (standard CLI convention), or
- (b) keep preview as the default and require e.g. `--execute` to rip.

**Test coverage is part of this item** (written alongside the change, not after):
- migrate the existing tests to pass `--dry-run` via the CLI instead of
  monkeypatching the `do_it` global;
- cover the chosen default behavior (bare invocation) and the `--dry-run` path,
  asserting that `--dry-run` prints the planned `Extract …` lines but never
  invokes `makemkvcon`.

## Known issues / error conditions

### Discs with no quality marker are not flagged

Every disc should carry **exactly one** quality marker — `(UHD)` or `(HD)` for a
`BDMV/` folder, `(SD)` for an `.iso`. Discs missing one are a fidelity violation,
and the two formats fail *differently*:

- A `BDMV/` folder with **no `(HD)`/`(UHD)`** isn't classified by
  `discover_title()` (both branches fail → returns `False`), so the walk recurses
  into it, finds no disc, and the title is **silently dropped** — never queued.
- An `.iso` with **no `(SD)`** is still classified as SD, but under an
  **unmarked key** (the `(SD)` strip is skipped), so junk stays in the key and it
  can mis-deduplicate.

Found in the captured library:

- `Network (1976) (Criterion Collection)` — a real Blu-ray that would be missed.
  (The two `Bruce Lee ... Supplements ... (Bonus Disc)` folders also lack a
  marker, but those are correctly skipped via `(Bonus Disc)` anyway.)

**Desired behavior** differs by format, because only the `BDMV` case is
ambiguous:

- **`.iso` → synthesize `(SD)`.** A DVD `.iso` is always SD, so a missing `(SD)`
  is unambiguous: treat the disc as if it were named `(SD)` (derive the key and
  the output/served `<name> (SD).mkv` from a synthesized marker). No warning
  needed — see the synthesis item below. This also fixes the footgun where an
  unmarked `.iso` looks for `<name>.mkv` instead of `<name> (SD).mkv` and gets
  needlessly re-ripped.
- **`BDMV` → warn.** A `BDMV` folder with no marker could be HD *or* UHD; we
  can't guess, so flag it with a warning so the user fixes the name.

**Status:** Fixed in storage — `Network (1976) (Criterion Collection)` is now
`Network (1976) (Criterion Collection) (HD)` (there is also a `(UHD)` copy, so it
dedups to UHD). The `tests/fixtures/Discs-Movies.txt` snapshot reflects the fix.
All 205 `.iso` files in the snapshot currently carry `(SD)`, so the synthesis
work below is defensive. **Still open:** warn on an unmarked `BDMV` folder.

### Synthesize `(SD)` for `.iso` files

Since every `.iso` is a DVD and therefore SD, the script shouldn't require the
`(SD)` marker to be present — it should **synthesize** it. Concretely, in the
`.iso` branch of `discover_title()` (and the corresponding `movie_name`
derivation in `main()`), treat a marker-less `.iso` as `(SD)`: strip an existing
`(SD)`, then key/name the title as `<title> (SD)` regardless. When implemented,
add a test that serves an unmarked `.iso` under its `<name> (SD).mkv` form and
expects "Nothing to do!".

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
