# Television support — implementation plan

Sequenced plan for adding Television extraction to `extract_titles.py`. The **decisions**
behind this design live in the [ADRs](adr/README.md); this document is the *how*
and the *order*. Episode-number mapping is **out of scope** for this plan; see
[ADR-0022](adr/0022-identify-episodes-by-corroborating-evidence.md).

> **Status (2026-06-23):** M1–M6 implemented on branch `television-support`
> (55 tests pass; movies golden preserved at 149/255/145 → 403). **M7
> (fidelity-aware upgrade) is deferred** — not needed for the current library.

## Guardrail principle

Television is **additive**. The movie pipeline is pinned by the golden regression
(`test_golden_*`: 149/255/145 → 403, "Nothing to do!"). Every milestone below
either leaves that test untouched (Television-only code) or is a behavior-preserving
refactor that must keep it green. No milestone is "done" until the suite is green.

## Data model

Replace the three module-level string dicts (`uhd_titles` / `hd_titles` /
`sd_titles`) with one record type that is the unit of extraction, passed as plain
lists between phases. This is the *proportionate* amount of structure — no class
hierarchies, registries, or config DSL.

```python
class Format(Enum):   BLURAY, DVD          # iso: vs file: makemkvcon source
class Quality(Enum):  UHD, HD, SD          # ordered: UHD > HD > SD
class Media(Enum):    MOVIE, TELEVISION

@dataclass(frozen=True)
class EpisodeRange:    # Television only
    season: int
    start: int
    end: int           # == start for a single-episode disc

@dataclass(frozen=True)
class Disc:
    source: Path           # BDMV folder / .iso / VIDEO_TS dir fed to makemkvcon
    fmt: Format
    quality: Quality       # RESOLVED: own marker if present, else folder default
    media: Media
    key: str               # dedup key: movie title, or show name
    out_subpath: Path      # location under EXTRACT_DIR
    span: EpisodeRange | None = None   # set iff media is Television

@dataclass(frozen=True)
class Problem:             # a disc that needs human attention (see Diagnostics)
    path: Path
    kind: str              # 'unresolved-fidelity' | 'unparsable-span' | ...
    detail: str            # what's wrong + how to fix it
```

**Fidelity resolution rule** (applied during `discover`, used everywhere after):
an entry's `quality` is its own `(UHD|HD|SD)` marker if it has one, else the
enclosing show-folder's marker, else a fidelity error (M6). Movies always carry
their own marker (degenerate case). Once resolved into `Disc.quality`, no later
phase cares where the marker came from.

## Phases (pure functions over `list[Disc]`)

1. `discover(root) -> list[Disc]` — walk + classify + parse; no globals.
2. `deduplicate(discs) -> list[Disc]` — movies: one winner per title (UHD>HD>SD);
   Television: per-*episode* best resolved fidelity, union coverage (keeps every disc that
   is the best source for ≥1 episode).
3. `plan(discs, extract_dir, service) -> list[Job]` — drop already-extracted /
   already-served; compute output path + makemkvcon source string.
4. `execute(jobs, dry_run) -> None` — the rip; `makemkvcon` / `.temp` / rename
   primitive is unchanged.

---

## Milestones

### M1 — Refactor movies onto `Disc` + phases (no behavior change)

- **Scope.** Movies only. Introduce the data model and the four phases; port the
  existing classification, dedup, and skip logic onto them.
- **Changes.** `discover_title`/`discover_dir` return `Disc`s instead of mutating
  globals; `main` becomes `discover → deduplicate → plan → execute`. Also widen
  the bonus-disc skip to the `(Bonus Disc` prefix (count-preserving; fixes the
  Citizen Kane feature/bonus collision).
- **Acceptance.** Existing suite stays **20/20 green** with no test edits beyond
  swapping the monkeypatched globals for the new entry points. This is the proof
  the refactor is behavior-preserving.
- **Guardrail.** The golden test is the whole point of doing this first.

### M2 — `--dry-run` CLI (the plan/execute split)

- **Scope.** Replace the `do_it` global with `argparse` / `main(argv)`; `plan`
  produces inspectable `Job`s, `execute` honors `--dry-run`. Closes the existing
  `TODO.md` item (decide default polarity there).
- **Acceptance.** `--dry-run` prints the planned `Extract …` lines and never
  calls `makemkvcon`; tests pass `--dry-run` instead of monkeypatching `do_it`; a
  `subprocess`-mocked test asserts the exact `makemkvcon` argv + output path per
  job (this finally covers the previously-untested extraction seam).

### M3 — Television discovery + span parsing

- **Scope.** Add the show-vs-movie discriminator (marked folder whose children
  are discs = show; marked disc = movie). For shows, descend one level and emit a
  `Disc` per child: quality via the **resolution rule** (disc's own marker, else
  show-folder default), `EpisodeRange` parsed from the disc name (`SxxEyy[-Ezz]`).
  A disc with no parsable span still extracts but is flagged (M6).
- **Acceptance.** Television discovery on the fixture yields per-disc records with correct
  show/quality/span; movies are unaffected (golden still green). New Television unit
  tests.

### M4 — Episode-level best-fidelity dedup

- **Scope.** For each episode of a show, the highest resolved fidelity across all
  its discs wins; keep every disc that is the best source for ≥1 episode, drop
  discs wholly superseded. Subsumes whole-show dedup (Baccano, Danger 5, Read or
  Die, Twin Peaks) and handles partial higher-fidelity coverage with no gaps.
- **Acceptance.** Tests: a two-fidelity show keeps the better source per episode;
  a partial-UHD overlay keeps UHD where present and HD elsewhere; a same-fidelity
  duplicate episode collapses to one; stable across re-runs.

### M5 — Television temp layout, serving-skip, config split

- **Scope.** Output `EXTRACT_DIR/<show> (Q)/<disc-span-name>/`, with per-disc
  `.temp`→rename atomicity (show folder is `makedirs(exist_ok=True)`). Add the
  range-existence serving-skip: glob `<Show> SxxEyy*` (any trailing title, any
  video extension) in the Television service root, locating the show folder by name
  ignoring the marker; skip a disc iff **all** episodes in its range are present.
  Split `SERVICE_DIRS`/naming by media type. **Baseline skip is fidelity-agnostic
  presence** — fidelity-aware upgrade is M7.
- **Acceptance.** Incremental re-run idempotency at disc granularity (drop a new
  season's discs → only those plan); range glob tolerates titled / `.m4v`
  episodes; tests use the Television fixtures.

### M6 — Diagnostics (the problems report)

- **Scope.** Thread a `Problem` collector through the phases and print a grouped
  report at the end of a run (and in `--dry-run`). Burn down the catalogue from
  [ADR-0021](adr/0021-diagnostics-report-problems.md): `unresolved-fidelity` (a `BDMV`/disc with no marker
  and no folder default — *stop silently dropping it*, the `Network` case),
  `unparsable-span` (a Television disc with no `SxxEyy[-Ezz]` — still rips, but
  can't range-skip), and `redundant-marker` (cosmetic hint). Replaces the
  standalone "warn on unmarked BDMV" TODO; pairs with "synthesize `(SD)`".
- **Acceptance.** Each problem `kind` is collected with a `path` + actionable
  `detail`; the report groups by kind; tests cover one case per kind (and that a
  clean library reports zero problems — so the golden movies fixture stays
  silent).

### M7 — Fidelity-aware upgrade (deferred)

- **Scope.** Make the serving-skip compare *resolved* served fidelity (file
  override, else service-folder default) against the disc's resolved fidelity: an
  episode served at lower fidelity is an **upgrade** → re-rip, output filename
  gains an override marker. Enables dropping in higher-fidelity volumes over time
  and having only the improved episodes re-rip, with no external state.
- **Acceptance.** Tests: an HD-served show + a UHD disc for some episodes plans
  exactly those episodes' disc and names outputs with the `(UHD)` override; an
  already-≥ served episode is skipped.
- **Note.** Not needed for the current library (no overlapping cross-fidelity
  episodes yet); the resolution rule keeps the door open without building it now.

---

## Open decisions (surface during M3/M6 cleanup)

- **Bonus-disc marker variants.** *Resolved:* widen the skip match to the
  `(Bonus Disc` prefix (no closing paren) so `(Bonus Disc 1 - The Seen)`,
  `(Bonus Disc 2)` etc. are skipped without renaming. Verified count-preserving
  for movies (still 403 winners) and it fixes a latent feature/bonus key
  collision (`Citizen Kane … (Bonus Disc 1)`). Implement as part of M1.
- **Non-episodic one-offs.** *Resolved:* they stay in **Television**, not Movies.
  The Television collection holds episodic shows, **Television specials / home video** (Elvis
  Aloha, This American Life home-video pieces), and **Television-miniseries cuts** of
  films (Fanny and Alexander, Scenes from a Marriage) that *intentionally coexist*
  with the feature-film versions in Movies. Keep the model uniform: everything in
  a Television folder is coded `SxxEyy`, with **specials / home video filed as Season 0
  (`S00Exx`)**; no separate "home video" media subtype. An uncoded disc is
  flagged by the M6 lint and always re-rips. **Movies and Television are independent
  collections — dedup is within-collection only; a title may appear in both by
  design.**
- **Per-disc quality within a show.** *Resolved:* adopt the **fidelity resolution
  rule** — the folder marker is a *default*, a per-item marker is an *override*. So
  `Twin Peaks S00E01 (UHD)` inside `Twin Peaks (HD)` is correct as-is (a UHD
  override), not an error. Redundant per-disc markers matching the folder are
  harmless. This feeds episode-level dedup (M4) and the deferred upgrade path (M7).

## Out of scope

- Mapping a ripped `titleNN.mkv` to a specific `SxxEyy`; proposed separately in
  [ADR-0022](adr/0022-identify-episodes-by-corroborating-evidence.md).
- A coverage-matched Television golden test (needs a service capture that overlaps the
  disc fixtures; today's `Service-Television.txt` pins the naming convention only).

## Dependency

M3+ assume the disc names follow the convention. Non-conforming names are tracked
separately for cleanup (see the cleanup list / `TODO.md`); until fixed, those
discs always re-rip and are flagged by the M6 lint.
