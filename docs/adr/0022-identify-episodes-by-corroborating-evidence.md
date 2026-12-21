# 22. Identify episodes by corroborating evidence

- **Status:** Proposed
- **Date:** 2026-12-20
- **Supersedes:** [ADR-0016](0016-episode-mapping-out-of-scope.md)

## Context

`makemkvcon all` rips a Television disc to `title00.mkv, title01.mkv …` in disc
order. Something has to decide that `title03.mkv` is `S01E06`, and that
`title00.mkv` is a "play all" title or a featurette rather than an episode.
[ADR-0016](0016-episode-mapping-out-of-scope.md) left this to a human because no
canonical source records disc title order. But that was "no single source is
reliable" read as "don't attempt it." A first pass that proposes a mapping is key
to processing discs in bulk, even when a human confirms it.

What we already know constrains the problem a lot:

- **The disc's range** ([ADR-0015](0015-mandate-episode-range.md)) gives the
  candidate episodes: `S01E05-E08` means exactly four, in order.
- **Disc order** is usually episode order, but not always.
- **The served library** ([ADR-0017](0017-serving-skip-by-range-existence.md)) may
  already hold some of these episodes from another release, giving exact local
  reference data.

No one signal is reliable on its own, but they fail in different ways, so they can
corroborate one another.

## Decision

Episode identification is a separate step, run on rip folders after extraction.
It **proposes** a mapping, with the evidence behind it, for a human to confirm. It
never renames on its own initiative while it is in doubt.

### Evidence framework

Each **signal** is a pluggable scorer. For one disc it scores every ripped title
against every candidate episode in the disc's range, and also against "not an
episode" (play all, extra, recap):

```
             E05   E06   E07   E08   not-episode
title00      .0    .0    .0    .0    .9    ← duration: ≈ sum of the others
title01      .8    .1    .0    .0    .1    ← subtitles
title02      .1    .7    .1    .0    .1
…
```

The step combines the signals' scores and solves the assignment for the whole disc
at once, so no two titles get the same episode. Disc order is a weak prior, not
proof. **Confidence** comes from how far the best assignment leads the runner-up
and from how many independent signals agree. When signals disagree, the disc is
flagged with what each signal said.

A signal that can't run (no subtitles on the disc, no reference data for the show)
abstains rather than voting. Adding a signal later means adding one more scorer.

### Signals

Built in this order, cheapest and most general first:

1. **Duration (mm:ss)** and **disc order.** Always available, through `ffprobe`
   or `makemkvcon info`. Durations mostly separate episodes from "play all" titles
   and extras rather than telling episodes apart. Online runtimes (TMDB/TVDB) are
   rounded to whole minutes and often one nominal value per series. The best
   reference is the served library: an episode already served from another release
   has an exact duration. Chapter count is a cheap extra in the same pass.
2. **Subtitles, cross-referenced with reference text.** Probably the strongest
   discriminator.
   - Disc subtitles are usually **bitmaps** (VobSub on DVD, PGS on Blu-ray), so
     they need OCR first. DVD closed captions (EIA-608), where present, are already
     text.
   - The best reference is a **full subtitle file per episode** (e.g.
     OpenSubtitles), not quotes: even noisy OCR text matches well against full
     dialogue with fuzzy comparison. Quote sites (Wikiquote and similar) are a
     sparse fallback. Text subtitles in the served library are a local reference.
3. **Title cards.** For shows that display the episode title on screen, extract
   frames from a window near the start of each title and read the text, matching it
   against episode titles from the metadata source. Near-certain when it hits, zero
   coverage for shows without cards, so it is **enabled per show** in config, with
   a time window and, if needed, a screen region.
4. **Synopsis matching.** Compare what happens in a title (its subtitle text, or
   sampled frames) with each candidate episode's synopsis from the metadata source.
   Covers shows with no reference subtitles and no title cards.

### Local LLM inference

A local multimodal model (served through an OpenAI-compatible endpoint configured
in `config.yaml`) can strengthen several signals:

- **Title cards:** a vision model reads stylized title-card text far more robustly
  than classic OCR, and can be asked whether a frame shows a title card at all.
  That reduces per-show setup to roughly "this show has title cards, look in the
  first N minutes."
- **Bitmap subtitle OCR:** fallback when classic OCR (tesseract and similar) does
  badly. Subtitles are high volume, so classic OCR stays the default.
- **Synopsis matching:** the language model reads a title's dialogue and judges
  which candidate synopsis fits. This is what makes signal 4 practical.
- **Episode vs. extra:** classify a title as episode, featurette, recap or "play
  all" from sampled frames and dialogue, backing up duration.

Model output is **one signal among several, never the referee**. Its scores
aren't calibrated, so it must agree with other evidence to produce a confident
mapping. Each call is cached, keyed by model, prompt and input hash, so re-runs are
reproducible and cheap.

### Output and approval

For each rip folder, the step writes a **proposal file** recording the proposed
mapping, the confidence, and each signal's scores and reasoning. A separate apply
step renames files into the service naming convention
(`<Show> SxxEyy[ <title>].<ext>`, [ADR-0017](0017-serving-skip-by-range-existence.md))
only for mappings a human has approved. Auto-applying high-confidence mappings can
be considered once the step has a track record.

### Packaging

The step lives **outside `extract_titles.py`**, which stays standard-library-only
and offline. Episode identification needs `ffmpeg`/`ffprobe`, OCR, network access
to metadata and subtitle services, a local LLM endpoint, and a local cache of
downloaded reference data. It also needs to re-run on folders ripped long ago.
Reference data is cached on disk so repeated runs don't hit rate-limited services.

## Consequences

- Turns per-disc manual identification into reviewing proposals, with the evidence
  laid out, and flags only the discs where the signals disagree.
- Adds external dependencies (`ffmpeg`, OCR, a local LLM, API keys) and network
  access, isolated in a separate step so the ripping path is unaffected.
- Online reference data has gaps and its own ordering problems: DVD order vs.
  broadcast order differs for some shows, and the metadata source must number
  episodes the way the served library (and Jellyfin) does.
- Per-show configuration (title cards) is ongoing upkeep, but optional.
- Uncalibrated model scores are contained by requiring corroboration, and every
  proposal is reviewable.

## Open questions

- **Metadata source:** *decided 2026-12-21:* **TMDB**, for Television as for movies
  ([ADR-0023](0023-name-the-movie-feature-after-ripping.md)), because one free key
  is the easiest setup. Jellyfin can't do these lookups for us: its remote search
  returns no runtimes or episode lists. Caveat: TMDB's season and episode
  numbering differs from TheTVDB's for some shows (mostly anime and specials). A
  disc range that doesn't fit TMDB's season is reported rather than matched, and
  TMDB "episode groups" (alternative orderings) can be selected per show if
  needed.
- **Dependencies and accounts:** `ffmpeg`, an OCR tool, TMDB and OpenSubtitles API
  keys (OpenSubtitles limits downloads), and the local LLM endpoint and model.
- **Discovering titles before ripping:** `makemkvcon info` could drop "play all"
  titles and extras before ripping, saving time and disk. That would put duration
  scoring in `extract_titles.py` itself and needs its own decision.
- **Auto-apply threshold:** whether, and at what confidence, mappings rename
  without review.
- **Real-disc check:** whether durations separate episodes from extras cleanly on
  this library's discs; needs `makemkvcon info` output from a few Television discs.
