# Television implementation — handoff report

One-time report on the autonomous build of Television support, written for you
(and for a future fresh context). Work is on branch **`television-support`**,
committed per milestone. **55 tests pass**; the movies golden regression
(149/255/145 → 403, "Nothing to do!") held throughout.

## TL;DR

- **M1–M6 implemented and tested.** M7 (fidelity-aware upgrade) is deliberately
  **not** built — no overlapping cross-fidelity episodes exist yet; the
  resolution rule leaves the door open.
- `extract_titles.py` was refactored from three string-dicts into a `Disc`-record
  pipeline (`discover → deduplicate → plan → execute`) with a `--dry-run` CLI and
  a problems report. Movies behave identically (golden-proven).
- Television end-to-end on the real fixtures: **352** discs planned to rip,
  **19** Parks-and-Recreation discs correctly skipped as already-served, **101**
  problems reported for your attention.
- Nothing is merged; review `git log television-support` (7 commits).

## How each milestone went

| Milestone | What shipped | Notes |
|---|---|---|
| **M1** Refactor movies → `Disc` | `Disc`/`Job`/enums; 4 pure phases; bonus-disc skip widened to `(Bonus Disc` prefix | Behavior-preserving; golden green. Also fixed a latent Citizen-Kane feature/bonus key collision. |
| **M2** `--dry-run` CLI | `argparse`, `main(argv)`; `execute(dry_run)`; default = execute | Tests migrated off the `do_it` global; `makemkvcon` argv now covered by a mocked test. |
| **M3** Television discovery | show-vs-movie discriminator, `_discover_show`, fidelity resolution rule, `SxxEyy[-Ezz]` parsing | Fixture: 388 discs / 60 shows / 0 misclassified; the Twin Peaks `S00E01 (UHD)` override resolves correctly. |
| **M4** Episode-level dedup | per-episode best-fidelity, union coverage | **Caught a real bug mid-flight** (see below). Fixture 388 → 371; only SD-superseded-by-HD dropped. |
| **M5** Temp layout + serving-skip | `EXTRACT_DIR/<Show (Q)>/<disc>/`; range-existence glob; `TELEVISION_SERVICE_DIRS` split | Real golden: Parks overlaps both fixtures (19/20 served). Guarded an `all([])`-is-`True` empty-range bug. |
| **M6** Diagnostics | `Problem` record threaded through phases; `report_problems()` | Unmarked BDMV is now **reported, not dropped**. 101 problems on the fixture. |

### The M4 bug worth knowing about

My first dedup rule (greedy "best source for ≥1 *unclaimed* episode") **dropped
distinct content**: `Read or Die (HD)` files an OVA *and* the TV series in one
folder, both numbered `S01E01-…`, so the OVA was dropped as a "duplicate" of the
series. Same with `Disneyland (SD)` (two different Disney series, both S01).

Fix: **only drop a disc when its episodes are bettered by *strictly higher*
fidelity; never drop same-fidelity overlaps.** A genuine same-fidelity duplicate
is kept (it just re-rips) and surfaced as an `episode-collision` problem instead
of being silently discarded. This matches the "do the work, report problems"
principle.

## What needs your clarification / follow-up

1. **Episode-collision review (now 32 flagged, 2 shows).** `Read or Die` and
   `Disneyland` misfilings were corrected (separate folders) — the diagnostic
   surfaced them. Remaining:
   - *Boundary typos* — `Battlestar Galactica S02E06-E10` **and** `S02E10-E13`
     both claim `E10` (and `S03` at `E09`). Fix the ranges to be gap-free.
   - *Audio editions* — `Ghost in the Shell - Stand Alone Complex` ships each
     disc as `(Dolby)` and `(DTS)` (28 discs = 14 blocks × 2). Not an error; the
     model has no audio dimension. Both are kept (so the DTS audio isn't lost).
     **Open design question:** add an audio-edition concept, or just pick one
     per show by hand? Left as-is for now.
2. **Unparsable spans (41 flagged)** — the Mad Men volume labels, Agent Carter,
   the `Ga Rei Zero E01E01` typo, and the one-off/film discs. These rip fine but
   never auto-skip until renamed. The provisional ranges are in
   `CLEANUP.local.md`; verify against disc title counts when you rip.
3. **Redundant markers (22 flagged)** — cosmetic only (mostly the Twin Peaks
   `(HD)` discs). Strip at leisure; ignoring them is fine.
4. **`--dry-run` default polarity.** I went with **execute-by-default** per your
   "inverse: a dry-run flag" framing. If you'd rather it default to preview and
   require `--execute`, it's a one-line change in `parse_args`.
5. **Multiple Television service roots?** Movies split Movies / Movies-Anime.
   `TELEVISION_SERVICE_DIRS` is a list and ready for more, but I only know of the
   one root (`…/Television/Rips`). Add others if they exist.
6. **`makemkvcon` itself is still only run for real by you.** Tests mock it
   (argv asserted). The first real Television rip is worth eyeballing — nothing
   has exercised the actual `.temp`→rename on a nested `<Show>/<disc>/` path on
   real hardware.

## Code markers left for future contexts

- `TODO(M6+)` in `_discover_show`: content nested under a show (e.g. an `Extras/`
  subfolder) is still classified by the movie path, so a stray *non-bonus* `.iso`
  there would be mis-typed as a movie. No such case in the fixture; left as a note.
- `TODO`/Up-next in `TODO.md`: synthesize `(SD)` for an unmarked `.iso` (movies)
  is still open (defensive; all current `.iso`s carry `(SD)`).

## Still open by design (not started)

- **M7 fidelity-aware upgrade** — re-rip an episode when a higher-fidelity disc
  arrives for an already-served episode. Spec in `docs/television-plan.md`;
  prerequisite (resolved-fidelity comparison on the service side) is satisfied by
  the resolution rule, so it's a clean future add.
- **Episode mapping** (disc title → `SxxEyy`) — intentionally a human job.

## Where things live

- Code: `extract_titles.py` (one module). Tests: `tests/test_extract_titles.py`.
- Decisions/rationale: `DECISIONS.md`. Build sequence: `docs/television-plan.md`.
- Your cleanup worklist (uncommitted): `CLEANUP.local.md`.
- Regenerate fixtures from live mounts: `update_fixtures.py`.
