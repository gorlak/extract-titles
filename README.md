# extract-titles

A tool for managing a physical disc backup library and turning it into a
streamable collection. `extract_titles.py` trawls a directory of disc backups
(DVD ISOs and Blu-ray / UHD `BDMV` folders), figures out which discs are worth
ripping, deduplicates across formats, and rips each title to MKV with
[`makemkvcon`](https://www.makemkv.com/). It handles both **movies** and
**television** (see [Television](#television)), and reports any discs it can't
fully handle instead of silently dropping them.

## What it does

The script is a pipeline of five phases over a `Disc` record:

1. **Discover** — recursively walk the discs directory, classifying each entry as a
   movie disc, a television show (a marked folder whose children are discs), a
   skip, or a directory to descend into.
2. **Deduplicate** — movies: keep only the highest-quality copy of each title,
   **UHD > Blu-ray (HD) > DVD (SD)**. Television: per-episode best fidelity (keep
   every disc that's the best source for some episode).
3. **Plan** — drop anything already extracted (in `extract_dir`) or already
   served, producing the list of rip jobs.
4. **Extract** — run each job through `makemkvcon` (unless `--dry-run`).
5. **Name features** — in each movie's rip folder, pick the feature film and
   rename it to `<disc name>.mkv`, or report the disc if it isn't clear.

Afterwards it prints a **problems report**: discs that need a human fix (no
quality marker, no episode range, etc.) — see [Diagnostics](#diagnostics).

Design rationale for every rule below lives in the
[architecture decision records](docs/adr/README.md);
the television build sequence is in [docs/television-plan.md](docs/television-plan.md).

### 1. Discovery

`discover_dir()` lists a directory and, for every non-hidden entry, calls
`discover_title()`:

- If it recognizes the entry as a disc, the walk does **not** descend into it.
- If `discover_title()` returns `False` and the entry is a directory, the walk
  recurses into it.

`discover_title()` classifies a path purely from its **name** (all checks are
substring matches against the full path) and from whether it contains a `BDMV`
subfolder:

| Condition                              | Result                          |
| -------------------------------------- | ------------------------------- |
| contains a `BDMV/` subdir + `(UHD)`    | UHD title                       |
| contains a `BDMV/` subdir + `(HD)`     | Blu-ray (HD) title              |
| path contains `.iso` (no `BDMV/`)      | DVD (SD) title                  |
| anything else                          | not a disc — recurse if a dir   |

Discs whose path contains any of the following markers are **skipped** before
classification:

| Marker                       | Reason                          |
| ---------------------------- | ------------------------------- |
| `(Broken)`                   | known-bad disc                  |
| `(Bonus Disc)`               | extras, not the feature         |
| `(Fullscreen)`               | prefer widescreen               |
| `(Interactive)`              | menu/interactive disc           |
| `(Side A)` / `(Side B)`      | dual-sided disc                 |
| `(3D)`                       | 3D variant                      |
| ` Cut)` / ` Edition)` / ` Version)` | special editions (e.g. Director's Cut) |

### 2. Title keys and deduplication

Each disc is stored under a **key** so that the same movie in different formats
collapses to one entry. The key is the part of the path **before** the quality
marker (`(UHD)`, `(HD)`, `(SD)`), stripped of surrounding whitespace, with
` (Criterion Collection)` removed (`sanitize_title()`).

Example — these three all produce the key `Blade Runner`:

```
Blade Runner (UHD)/BDMV/...
Blade Runner (HD)/BDMV/...
Blade Runner (SD).iso
```

During deduplication the UHD copy wins, then HD, then SD.

### 3. Extraction

For each deduplicated title:

- DVDs: rip from `iso:<path>` (or `VIDEO_TS/` if the entry is an unpacked
  folder).
- Blu-ray / UHD: rip from `file:<path>/BDMV`.
- **Skip** if the movie already exists in `extract_dir`, or if a
  `<title>.mkv` already exists in any of the `movie_service_dirs`.

Output is written to a `<title>.temp` folder first and only renamed to the final
name once `makemkvcon` succeeds, so an interrupted rip never looks complete.

### 4. Feature naming (movies)

A movie disc rips every title over 2 minutes, often including the feature twice
(the authored playlist and the raw stream behind it). After extraction, the script
probes each MKV in a movie's rip folder with `ffprobe` and picks the feature the
way you would by hand
([ADR-0023](docs/adr/0023-name-the-movie-feature-after-ripping.md)):

1. ignore titles more than 15% away from the film's runtime on TMDB, looked up by
   the title and year in the disc name (short films and the like usually match
   nothing, so they're left to you);
2. take the biggest titles (within 2% of the largest);
3. among those, the one with chapter marks;
4. failing that, the one with the most audio tracks.

The feature is renamed in place to `<disc name>.mkv`; the other titles are left
for you to check and clear out, and moving the feature into a service folder is
up to you. If the choice isn't clear (two cuts of the film, say), nothing is
renamed and the disc is reported as `feature-not-named` with each candidate's
details. Folders ripped by earlier runs are named too; a movie that's already
served is skipped.

## Configuration

Copy `config.yaml.example` to `config.yaml` (not committed) and fill in your
paths:

| Key | Meaning |
| --- | --- |
| `extract_dir` | Where ripped MKVs are written. |
| `movie_service_dirs` | Movie folders of already-served titles; used to skip re-ripping. |
| `television_service_dirs` | Television service root(s); used for the episode-range serving-skip. |
| `makemkvcon_path` | Path to `makemkvcon` (optional; default `/usr/bin/makemkvcon`). |
| `ffprobe_path` | Path to `ffprobe`, used for feature naming (optional; default `/usr/bin/ffprobe`). |
| `tmdb_key_file` | File holding a TMDB read access token, used for feature naming (optional; without it, no features are named). |

Titles are also normalized with `collection_strings` in the script (e.g.
` (Criterion Collection)` is stripped).

### Safety notes

- The script **never deletes** rip output. If a `<title>.temp` folder already
  exists it refuses to re-rip and reports it for you to remove. (The one
  exception: a `.temp` folder that a failed rip left empty is removed.)
- Extraction writes to `<out>.temp` and only renames to the final name on success,
  so an interrupted rip never looks complete.
- Use `--dry-run` to preview the plan without ripping anything.

## Usage

Pass the discs directory (default: the current directory):

```bash
# Preview: print the plan, the features it would name, and the problems report
./extract_titles.py --dry-run /mnt/discs/Movies

# Real run: rip and name features (default is execute)
./extract_titles.py /mnt/discs/Movies
```

## Library naming convention

Because classification is driven entirely by names, the library must follow a
convention. A title folder/file is named:

```
<Movie Title> (<QUALITY>)[ (<other markers>)]
```

where `<QUALITY>` is `UHD`, `HD`, or `SD`. Blu-ray/UHD titles are folders
containing a `BDMV/` subdirectory; DVDs are `.iso` files (or folders containing
`VIDEO_TS/`).

```
Library/
├── Blade Runner (UHD)/
│   └── BDMV/...
├── Seven Samurai (Criterion Collection) (HD)/
│   └── BDMV/...
├── The Thing (SD).iso
├── Akira (Broken) (HD)/        # skipped: (Broken)
└── Dune (Extended Edition) (HD)/   # skipped: " Edition)"
```

## Television

A **show folder** carries the quality marker and contains one folder/`.iso` per
disc; each disc names the **episode range** it covers as `SxxEyy-Ezz` (single
episode: `SxxEyy`; specials/home-video: `S00Eyy`):

```
Television/
├── Chernobyl (UHD)/
│   ├── Chernobyl S01E01-E03/ └─ BDMV/...
│   └── Chernobyl S01E04-E05/ └─ BDMV/...
├── 24 (SD)/
│   └── 24 (2001) S01E01-E04.iso
└── Twin Peaks (HD)/
    ├── Twin Peaks S01E01-E03/        └─ BDMV/...   # inherits (HD)
    └── Twin Peaks S00E01 (UHD)/      └─ BDMV/...   # per-disc override -> UHD
```

Key rules (full rationale in the [ADRs](docs/adr/README.md)):

- **Fidelity resolution:** a disc's quality is its own marker if present, else the
  show-folder default. So a show is normally single-fidelity with clean disc
  names, and exceptions (a UHD special in an HD set) are marked per-disc.
- **Per-episode dedup:** if a show exists in two fidelities, each episode is kept
  at its best available quality; lower-fidelity discs that are wholly superseded
  are dropped. Same-fidelity overlaps are **never** dropped (they may be distinct
  content) — they're flagged instead.
- **Serving-skip:** a disc is skipped only when **every** episode in its range
  already exists in `TELEVISION_SERVICE_DIRS` (matched as `<Show> SxxEyy*`,
  tolerating a trailing episode title and any video extension).
- **Episode → file mapping is *your* job, for now.** The script rips a disc's
  titles into `EXTRACT_DIR/<Show (Q)>/<disc>/`; you identify and rename the
  episodes. [ADR-0022](docs/adr/0022-identify-episodes-by-corroborating-evidence.md)
  (proposed) adds a separate step that proposes the mapping from durations,
  subtitles, title cards and synopses, for you to confirm.

## Diagnostics

After a run (and in `--dry-run`), the script prints a **problems report** of discs
that need a human fix rather than silently dropping them:

- `unresolved-fidelity` — a `BDMV` disc with no quality marker (can't classify it).
- `unparsable-span` — a Television disc with no `SxxEyy` range (rips, but can't be
  serving-skipped).
- `redundant-marker` — a per-disc marker matching the show default (cosmetic).
- `episode-collision` — two same-fidelity discs in one show share episode numbers
  (a duplicate to delete, or distinct content to renumber).
- `extract-failed` — `makemkvcon` failed or couldn't start. An empty `.temp`
  folder is removed so a re-run can retry; partial output is kept.
- `stale-temp` — a `.temp` folder left by an earlier rip blocks this disc; check
  it, delete it, and re-run.
- `feature-not-named` — a movie's rip folder has no clear feature (alternate cuts,
  no title near TMDB's runtime, or the film not found on TMDB); rename the right
  title to `<disc name>.mkv`.

The script exits with status 1 when any queued rip didn't complete
(`extract-failed` or `stale-temp`), and 0 otherwise.

## Testing

See [TESTING.md](TESTING.md) for the recommended directory-fixture format and
how the test suite reconstructs a throwaway library to exercise discovery and
deduplication.
