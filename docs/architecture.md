# Architecture

How `extract_titles.py` works, phase by phase. The reasoning behind each rule is in
the [architecture decision records](adr/README.md), linked from each section; this
page describes what the code does.

## Pipeline

The script is a pipeline of five phases over a `Disc` record:

1. **Discover** — walk the discs directory, classifying each entry as a movie disc,
   a Television show, a disc to skip, or a directory to descend into.
2. **Deduplicate** — movies: keep only the highest-quality copy of each title,
   **UHD > Blu-ray (HD) > DVD (SD)**. Television: per-episode best fidelity.
3. **Plan** — drop anything already extracted (in `extract_dir`) or already served,
   producing the list of rip jobs.
4. **Extract** — run each job through `makemkvcon` (unless `--dry-run`).
5. **Name features** — in each movie's rip folder, pick the feature film and rename
   it to `<disc name>.mkv`, or report the disc if it isn't clear.

Throughout, discs the script can't fully handle are collected as **problems** and
reported at the end (see [Problems report](#problems-report)).

## Discovery

[ADR-0002](adr/0002-classify-discs-by-name.md),
[ADR-0003](adr/0003-quality-marker-on-disc-entry.md),
[ADR-0005](adr/0005-skip-markers-are-substring-matches.md),
[ADR-0010](adr/0010-show-is-a-separate-extraction-unit.md)

`discover()` walks the discs directory. For every non-hidden entry, `_classify()`
decides what it is, purely from its **name** (substring matches against the full
path) and from whether it contains a `BDMV` subfolder. It never opens a disc.

| Condition                              | Result                          |
| -------------------------------------- | ------------------------------- |
| contains a `BDMV/` subdir + `(UHD)`    | UHD movie disc                  |
| contains a `BDMV/` subdir + `(HD)`     | Blu-ray (HD) movie disc         |
| contains a `BDMV/` subdir, no marker   | reported as `unresolved-fidelity` |
| path contains `.iso` (no `BDMV/`)      | DVD (SD) movie disc             |
| a marked folder whose children are discs | Television show (see [Television](#television)) |
| anything else                          | not a disc — recurse if a dir   |

The walk doesn't descend into a disc. Before classification, a path containing
any of the `SKIP_MARKERS` (`(Broken)`, `(Bonus Disc`, alternate cuts, …) is
skipped; [naming.md](naming.md#discs-that-are-skipped) lists them and when to use
each. All the naming rules discovery relies on are in [naming.md](naming.md).

## Title keys and deduplication

[ADR-0004](adr/0004-one-winner-per-movie.md),
[ADR-0006](adr/0006-normalize-criterion-collection.md)

Each movie disc is stored under a **key** so that the same film in different
formats collapses to one entry. The key is the part of the path **before** the
quality marker, with ` (Criterion Collection)` removed (`sanitize_title()`,
driven by `collection_strings`). These three all produce the key `Blade Runner`:

```
Blade Runner (UHD)/BDMV/...
Blade Runner (HD)/BDMV/...
Blade Runner (SD).iso
```

The UHD copy wins, then HD, then SD. Because the key includes the path, two
copies only deduplicate when they sit in the same folder relative to the discs
directory ([ADR-0009](adr/0009-discs-directory-and-relative-paths.md)).

## Extraction

[ADR-0007](adr/0007-idempotent-incremental-reruns.md),
[ADR-0008](adr/0008-safety-never-delete.md)

For each winning disc:

- DVDs rip from `iso:<path>` (or its `VIDEO_TS/` if the entry is an unpacked
  folder); Blu-ray and UHD rip from `file:<path>/BDMV`.
- **Skipped** if it's already extracted (`<extract_dir>/<name>/` exists) or already
  served (`<name>.mkv` in one of the `movie_service_dirs`).
- `makemkvcon mkv <source> all` writes every title over 2 minutes into
  `<extract_dir>/<name>.temp/`, which is renamed to `<name>/` only once
  `makemkvcon` succeeds, so an interrupted rip never looks complete.
- A `.temp` folder left by an earlier run blocks the disc (`stale-temp`); the
  script never deletes it. After a failed rip, the `.temp` folder is removed only
  if it's empty, so a retry isn't blocked; partial output is kept.

Television discs rip the same way, into `<extract_dir>/<Show (Q)>/<disc>/`.

## Feature naming (movies)

[ADR-0023](adr/0023-name-the-movie-feature-after-ripping.md)

A movie disc often rips the feature twice: the authored playlist (with chapter
marks) and the raw stream behind it. After extraction, each movie rip folder
without a `<disc name>.mkv` yet is named:

1. Look up the film's runtime on TMDB, by the title and year in the disc name. It
   must be the only result whose title (or original title) matches, ignoring case
   and punctuation, from that year.
2. Probe each MKV with `ffprobe` for its length, size, chapters and audio tracks.
3. Drop titles more than 15% away from TMDB's runtime.
4. Keep the biggest titles (within 2% of the largest), then the one with chapter
   marks, then the one with the most audio tracks.
5. Rename the winner to `<disc name>.mkv` in place. The other titles are left.

When there's no clear winner (alternate cuts, no TMDB match, no key, nothing near
the runtime), nothing is renamed and the disc is reported as `feature-not-named`.
A movie that's already served is skipped, so a leftover duplicate is never renamed
after the feature has moved to the service folder.

## Television

[ADR-0010](adr/0010-show-is-a-separate-extraction-unit.md) to
[ADR-0019](adr/0019-move-offline-is-optional.md);
[ADR-0022](adr/0022-identify-episodes-by-corroborating-evidence.md) (proposed)

- **Shows:** a show folder carries the quality marker and holds one disc per
  folder or `.iso`, each named with its episode range `SxxEyy-Ezz`.
- **Fidelity resolution:** a disc's quality is its own marker if present, else the
  show folder's. The same rule resolves served files' fidelity.
- **Per-episode dedup:** if a show exists in two fidelities, each episode is kept
  at its best available quality, and lower-fidelity discs that are wholly
  superseded are dropped. Same-fidelity overlaps are **never** dropped (they may be
  distinct content); they're reported as `episode-collision`.
- **Serving-skip:** a disc is skipped only when **every** episode in its range
  already exists in a `television_service_dirs` show folder, matched as
  `<Show> SxxEyy*` (any trailing episode title, any video extension), with the
  show folder found by name ignoring its quality marker.
- **Episodes aren't identified yet:** a disc's titles are ripped but not mapped to
  episode numbers. ADR-0022 proposes how.

## Problems report

[ADR-0021](adr/0021-diagnostics-report-problems.md)

After a run (and in `--dry-run`), the script prints the discs that need a human fix,
grouped by kind:

| Kind | Meaning |
| --- | --- |
| `unresolved-fidelity` | A `BDMV` disc with no quality marker; it can't be classified. |
| `unparsable-span` | A Television disc with no `SxxEyy` range; it rips, but can't be serving-skipped. |
| `redundant-marker` | A per-disc marker matching the show folder's (cosmetic). |
| `episode-collision` | Two same-fidelity discs in one show share episode numbers. |
| `extract-failed` | `makemkvcon` failed or couldn't start. |
| `stale-temp` | A `.temp` folder from an earlier rip blocks this disc. |
| `feature-not-named` | A movie's rip folder has no clear feature. |

The script exits with status 1 when a queued rip didn't complete
(`extract-failed` or `stale-temp`), and 0 otherwise.
[workflow.md](workflow.md#fixing-problems) says what to do about each kind.
