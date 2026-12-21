# Naming

The script recognizes discs by **name alone**: it never opens a disc to see what's
on it ([ADR-0002](adr/0002-classify-discs-by-name.md)). A disc that's misnamed is
skipped, ripped under the wrong key, or ripped on every run. This page is the
complete set of rules. When a name breaks one, the problems report says so; see
[Common mistakes](#common-mistakes).

## Movie discs

```
<Title> (<Year>) [(Criterion Collection)] (<UHD|HD|SD>)
```

```
Movies/
├── Brick (2006) (UHD)/                                └─ BDMV/...
├── Brick (2006) (HD)/                                 └─ BDMV/...
├── Seven Samurai (1954) (Criterion Collection) (HD)/  └─ BDMV/...
├── The Thing (1982) (SD).iso
└── Alien (1979) (SD).iso/                             └─ VIDEO_TS/...
```

- **Blu-ray and UHD discs are folders** containing `BDMV/`, marked `(HD)` or
  `(UHD)`. A `BDMV` folder with neither is reported as `unresolved-fidelity` and
  not ripped.
- **DVDs are `.iso` files**, marked `(SD)`. An unpacked DVD works too: a folder
  named `….iso` containing `VIDEO_TS/`.
- **One quality marker per disc**, and it must be the last thing in the name.
- **Include the year.** It tells films apart on TMDB, which the script uses to find
  the feature. It must come right before the quality marker, with only
  `(Criterion Collection)` allowed between them.
- **Copies of a film in several formats must have the same title and year** and sit
  in the same folder; only the best copy is ripped (UHD, then HD, then SD).
  `(Criterion Collection)` is ignored when comparing, so a Criterion and a plain
  release count as the same film
  ([ADR-0004](adr/0004-one-winner-per-movie.md),
  [ADR-0006](adr/0006-normalize-criterion-collection.md)).
- **The title should match TMDB's.** Case and punctuation don't matter
  (`Dr Caligari` matches `Dr. Caligari`), and TMDB's original-language title works
  too.

## Discs that are skipped

A disc is skipped, without being reported, when its path contains any of these
([ADR-0005](adr/0005-skip-markers-are-substring-matches.md)). The match is a plain
substring anywhere in the path, so a marker in a parent folder's name skips
everything inside it.

| Marker | Use it for |
| --- | --- |
| `(Broken)` | a disc that doesn't read |
| `(Bonus Disc` | extras discs; also matches `(Bonus Disc 2)`, `(Bonus Disc 2 - The Unseen)` |
| `(Fullscreen)` | a full-screen release, when the widescreen one is preferred |
| `(Interactive)` | menu-driven or game discs |
| `(Side A)`, `(Side B)` | the sides of a double-sided disc |
| `(3D)` | 3D releases |
| `… Cut)`, `… Edition)`, `… Version)` | alternate cuts: `(Director's Cut)`, `(Extended Edition)`, `(Uncut Version)` |

Alternate cuts are skipped so that only the main version of a film is ripped
automatically. To rip a cut anyway, rip it by hand.

## Television discs

```
<Show> (<UHD|HD|SD>)/
    <Show> S<season>E<first>-E<last> [(<UHD|HD|SD>)]
```

```
Television/
├── Chernobyl (UHD)/
│   ├── Chernobyl S01E01-E03/          └─ BDMV/...
│   └── Chernobyl S01E04-E05/          └─ BDMV/...
├── Comedy Central Presents (SD)/
│   └── Comedy Central Presents S01E01-E08.iso
└── Twin Peaks (HD)/
    ├── Twin Peaks S01E01-E03/         └─ BDMV/...   # (HD), from the folder
    └── Twin Peaks S00E01 (UHD)/       └─ BDMV/...   # (UHD), its own marker
```

- **A show is a folder with a quality marker** whose entries are discs: `BDMV`
  folders or `.iso` files
  ([ADR-0010](adr/0010-show-is-a-separate-extraction-unit.md)).
- **The folder's marker is every disc's default.** A disc with a different quality
  carries its own marker, which overrides it. A disc marker that repeats the
  folder's is harmless but reported as `redundant-marker`
  ([ADR-0011](adr/0011-fidelity-folder-default-with-override.md)).
- **Every disc names the episodes it holds**: `S01E05-E08`, or `S01E05` for a
  single episode. Two digits are the convention; `S1E5` works too. The range lets the script skip a disc once all its episodes are
  served, and tells episode identification what to expect. A disc without one is
  reported as `unparsable-span` and ripped on every run
  ([ADR-0015](adr/0015-mandate-episode-range.md)).
- **Discs in one show mustn't claim the same episode** at the same quality. If they
  do, both are kept and reported as `episode-collision`.
- **Specials, home video and one-off programs go in season 0** (`S00E01`). Concerts
  and other home video belong with Television, not Movies
  ([ADR-0012](adr/0012-television-is-a-collection.md)).
- **The show name must match its service folder's**, ignoring quality markers:
  that's how served episodes are found.
- Skip markers apply inside shows too, so `(Bonus Disc` skips a show's extras disc.

## Served files

The script skips a disc whose content is already served, so served files must be
named as it expects
([ADR-0007](adr/0007-idempotent-incremental-reruns.md),
[ADR-0017](adr/0017-serving-skip-by-range-existence.md)).

- **Movies:** `<disc name>.mkv`, exactly, in one of the `movie_service_dirs`:
  `Brick (2006) (UHD).mkv`. This is the name the script gives the feature it picks,
  so moving the file unchanged is enough. Any other name and the disc rips again.
- **Television:** `<Show> SxxEyy[ <episode title>].<ext>`, flat in the show's
  folder (no `Season 01/` subfolders), in one of the `television_service_dirs`.
  The show folder may carry a quality marker or not. Episode titles and `.mkv` or
  `.m4v` are all fine: `Chernobyl S01E02 Please Remain Calm.mkv`.
- **Alternate cuts** are served with Jellyfin's `{edition-…}` naming
  (`Blade Runner (1982) {edition-Final Cut}.mkv`). The script skips cut discs, so
  these never clash.

## Common mistakes

Taken from the real library, with what the problems report shows for each.

| Name | Problem | Fix |
| --- | --- | --- |
| `Network (1976) (Criterion Collection)/` with `BDMV/` | `unresolved-fidelity` | Add the quality: `… (Criterion Collection) (HD)` |
| `MAD_MEN_S1_D1` | `unparsable-span` | Name the episodes: `Mad Men S01E01-E04` |
| `Marvel's Agent Carter (Disc 1)` | `unparsable-span` | A disc number isn't a range: `Marvel's Agent Carter S01E01-E03` |
| `Ga Rei Zero E01E01` | `unparsable-span` | Season and range: `Ga Rei Zero S01E01` |
| `Battlestar Galactica S02E06-E10` and `S02E10-E13` | `episode-collision` | Ranges mustn't overlap: `S02E06-E10` and `S02E11-E13` |
| An OVA and a series in one folder, both numbered `S01` | `episode-collision` | Separate show folders, or number the OVA as season 0 |
| The same show in two audio formats, `(Dolby)` and `(DTS)` | `episode-collision` | Not an error: keep both, or set one aside |
| `Brick (UHD)` | `feature-not-named` | Add the year: `Brick (2006) (UHD)` |
| `Brick (2006) (UHD) (Steelbook)` | `feature-not-named` | Drop the extra marker: anything besides `(Criterion Collection)` hides the year from TMDB |
