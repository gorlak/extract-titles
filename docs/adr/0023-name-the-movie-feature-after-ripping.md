# 23. Name the movie feature after ripping

- **Status:** Proposed
- **Date:** 2026-12-21

## Context

A movie disc rips with `makemkvcon mkv <disc> all` into
`<extract_dir>/<disc name>/`, one MKV per title over MakeMKV's 2-minute minimum.
Only the feature is served, as `<disc name>.mkv`. By hand, the feature is found
among the titles and renamed to the disc folder's name. The rest is kept until the
pick is verified, then cleared out. The master disc images are kept on offline
storage, so a wrong pick can always be re-ripped.

The manual procedure, in order:

1. Take the **biggest** titles.
2. Among those, the one with **chapter marks** is the feature.
3. If none (or several) of the biggest have chapters, pick the one with the **most
   complete set of audio tracks**.
4. Throughout, discard titles whose length is far from the film's **expected
   runtime**. Some discs present a long jumble of stitched-together segments that
   isn't the feature.

Short films and other videography discs have no single feature and are left to a
human.

The first production batch (four UHD discs, 2026-12-21) shows the common cases:

- **Brick, Mystery Men, Xanadu:** two identical titles each, the authored playlist
  (with chapters) and the raw stream file behind it (without). Size, length and
  audio tie exactly; only the chapter marks tell them apart.
- **The Cabinet of Dr Caligari:** two playlists, both with chapters and the same
  audio, 10 seconds apart in length. On viewing, the longer one (`t01`) has music
  over the restoration credits, retimed to let the music run; the other is silent
  there. `t01` was chosen. No size, chapter or audio rule could have told them
  apart; only a human can choose.

## Decision

After extraction, the script names the feature of each movie rip folder that
doesn't yet hold a `<disc name>.mkv`, including folders ripped by earlier runs.

**Look up the runtime** on TMDB, the source Jellyfin uses for movie metadata.
The disc name gives the title and year (`Brick (2006) (UHD)` → "Brick", 2006).
The film must be the only TMDB result whose title (or original title) matches,
ignoring case and punctuation, and whose release year matches. Otherwise there's
no runtime to check against, and nothing is renamed.

**Probe** each MKV in the folder with `ffprobe` for its length, size, chapter
count and audio tracks.

**Choose**, following the manual procedure:

1. Drop titles more than 15% away from TMDB's runtime. TMDB lists whole minutes,
   usually for the theatrical cut, so the margin allows for a somewhat longer or
   shorter cut. This also drops stitched-together jumbles, and on short-film and
   videography discs it usually leaves nothing, so those are left to the user.
2. If none is left, there's no clear feature.
3. Keep the biggest titles: those within 2% of the largest title's size, so a
   playlist and the identical raw stream behind it count as tied.
4. If exactly one of those has chapters, it's the feature.
5. Otherwise, among the tied titles with chapters (or all the tied titles, if none
   has chapters), pick the one with the most audio tracks, then the most total
   audio channels.
6. If that still leaves a tie, there's no clear feature.

**Rename** the feature to `<disc name>.mkv` in place. Nothing is moved and nothing
is deleted: the user moves the feature into a service folder and, after checking
it, clears out the other titles.

**When it isn't clear, rename nothing.** The disc is reported as
`feature-not-named` ([ADR-0021](0021-diagnostics-report-problems.md)), listing
each candidate's length, size, chapters and audio so the choice is quick, and it's
reported again on every run until the user renames a title.

**A movie already served is skipped**, so once the feature has moved to a service
folder, a leftover duplicate isn't picked and renamed in its place.

`--dry-run` probes too (it only reads the MKVs) and shows what would be renamed.

Television is unchanged; [ADR-0022](0022-identify-episodes-by-corroborating-evidence.md)
covers it.

## Consequences

- No hand renaming for the common case, and the script remains a ripping tool: it
  doesn't move files into the service folders or tidy them.
- Ripping `all` is kept. Discs that expose the feature twice cost twice the I/O,
  but the leftovers are what the user checks the pick against before clearing out.
- A wrong pick is cheap to fix, since every title is still in the rip folder.
  Close calls are reported, not guessed.
- Discs with several cuts of the film will usually be reported, which is intended:
  which cut to serve is a human choice.
- Adds `ffprobe` (from ffmpeg) as a dependency, configurable as `ffprobe_path`.
- Adds network access to TMDB, with a read access token kept in a file that
  `config.yaml` points at (`tmdb_key_file`). Without it, nothing is renamed and
  each unnamed rip folder is reported. Each run looks up only the films whose rip
  folders still need naming.
- A disc that is a single short film with its own TMDB entry matches its runtime
  and is named like a feature.
- The thresholds (2% size tie, 15% runtime tolerance) are starting points, to be
  adjusted as more discs go through. On the first batch, the features were within
  a minute of TMDB's runtimes (Brick 109.9 vs 110 min, Mystery Men 121.5 vs 121,
  Caligari 77.1 vs 76, Xanadu 95.9 vs 96).
