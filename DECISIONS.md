# Design decisions

A record of the trade-offs behind how `extract_titles.py` classifies and extracts
discs. The **Movies** section captures the decisions embodied in the script as it
exists today; the **Television** section captures the agreed design for Television
support (not yet implemented — see `TODO.md`).

Each entry is *Decision → Why → Trade-off*, so the reasoning survives even when
the convention later looks "obvious."

---

## Movies

### Classify discs by name, never by probing contents

**Why.** Discovery is a pure walk of the directory tree (`os.listdir` / `isdir` /
`isfile`) plus substring checks on path names. It never opens a disc or runs
`makemkvcon` to inspect titles.

**Trade-off.** Fast, dependency-free, and trivial to test (an empty skeleton
filesystem reproduces real behavior). The cost is that **everything rides on
disciplined naming** — a mis-named disc is silently misclassified, and substring
matching can over-match (see below).

### Quality marker `(UHD)` / `(HD)` / `(SD)` on the disc entry

**Why.** The marker is the single source of truth for a disc's fidelity, placed
directly on the disc folder/`.iso`. It drives both classification and the key
used for cross-format dedup.

**Trade-off.** Explicit and self-documenting per disc. The cost is one marker per
disc to maintain. (Television makes the opposite choice — see there.)

### One winner per title, deduplicated UHD > HD > SD

**Why.** The same film often exists as DVD, Blu-ray, and UHD. The title key is
the name with the marker (and `(Criterion Collection)`) stripped, so all formats
collapse to one key; the highest-quality copy wins.

**Trade-off.** You rip each movie once, at best quality, automatically. The
assumption baked in is that you *only ever* want the top format — there's no way
to keep, say, both a theatrical SD and a UHD of the same title under this scheme
except by differentiating their names (which is what edition markers do).

### Skip markers are loose substring matches

**Why.** Discs to ignore are flagged by substrings anywhere in the path:
`(Broken)`, `(Fullscreen)`, `(Interactive)`, `(Side A/B)`, `(3D)`, editions via
` Cut)` / ` Edition)` / ` Version)`, and bonus discs via the **prefix**
`(Bonus Disc` (open paren, no close) so numbered/elaborated variants —
`(Bonus Disc 1)`, `(Bonus Disc 2 - The Unseen)` — are caught alongside the bare
`(Bonus Disc)`.

**Trade-off.** Dead simple to extend — add a string. The cost is precision: ` Cut)`
matches *any* title ending in "… Cut)", and `.iso` is matched anywhere in a path,
so the rules are blunt instruments that depend on naming not colliding with them.
The `(Bonus Disc` prefix also *fixes a latent bug*: a bonus disc's name strips to
the same key as its feature (e.g. `Citizen Kane (1941) … (Bonus Disc 1)` →
`Citizen Kane (1941)`), so the old exact `(Bonus Disc)` match let a numbered bonus
disc collide with — and, depending on `listdir` order, overwrite — the feature.
Skipping it removes the collision while leaving the deduped winner set unchanged.

### `(Criterion Collection)` is normalized out of the title key

**Why.** A Criterion release and a plain release of the same film should
deduplicate together, so ` (Criterion Collection)` is stripped when forming the
key (`collection_strings`).

**Trade-off.** Cross-edition dedup "just works" for the one collection that needed
it; extending to other collections is a one-line list addition, but each is a
hand-maintained special case.

### Idempotent, incremental re-runs

**Why.** A title is skipped if it is already extracted (`EXTRACT_DIR/<name>`) or
already served (`<name>.mkv` in a `SERVICE_DIRS` folder). So the workflow is:
drop more disc folders into the library, re-run, and only the *new* titles rip.

**Trade-off.** Re-runs are cheap and safe to repeat. The serving check couples the
script to the service-side naming convention (`<disc basename>.mkv`).

### Safety: never delete; extract to `.temp` then rename; dry-run by default

**Why.** The script writes to `<out>.temp` and only renames to the final name
after `makemkvcon` succeeds, so an interrupted rip never looks complete. It
refuses to re-extract if a `.temp` exists, and never deletes anything. Extraction
is gated behind a flag that defaults to off.

**Trade-off.** Hard to corrupt the library or lose data; the cost is manual
cleanup of stale `.temp` folders and (today) editing the source to actually run.
(Replacing the source-edit flag with a `--dry-run` CLI option is queued in
`TODO.md`.)

### Run-from-inside-`BACKUP_DIR` (relative paths)

**Why.** `BACKUP_DIR` defaults to `.` and the script is run from inside the disc
library, so discovered paths are relative (`./Title …`).

**Trade-off.** Keeps `movie_name` derivation and the serving check working
(notably for `.iso`, whose `movie_name` keeps its path prefix). The cost is a
latent fragility: pointing the script at an absolute `BACKUP_DIR` would break the
`.iso` serving check. Worth removing when the CLI flags land.

---

## Television

Television introduces axes movies don't have: a **show** contains **multiple discs**, and
each disc holds **multiple episodes**. These decisions adapt the pipeline without
disturbing the movie path.

### A show is a different extraction unit than a movie

**Why.** Movies are "one disc → one title → one output, dedup to one winner." Television
is "one show → N discs → each disc → many episodes." Reusing the movie
dedup-collapse is actively wrong: pointed at the Television tree today, the script
collapses every disc of a show to a single key and they overwrite each other
(Chernobyl keeps 1 of 2 discs, Loki 1 of 4, merging seasons).

**Trade-off.** Television needs its own discovery + extraction path. Discriminator: a
marked entry that *is itself* a disc (BDMV/`.iso`) → movie; a marked **folder
whose children are discs** → show. This keeps the two paths cleanly separated.

### Fidelity = show-folder default + optional per-item override (one resolution rule)

**Why.** A show has many discs, so marking the folder once is far less to maintain
than marking every disc. But a show *can* legitimately mix fidelity (e.g. Twin
Peaks ships the international pilot in UHD inside an otherwise-HD set), so the
folder marker is a **default**, not an absolute. One rule resolves fidelity
everywhere — discs *and* service files, Television *and* movies:

> **Resolved fidelity** = the entry's own `(UHD|HD|SD)` marker if present; **else**
> the enclosing show-folder's marker; **else** a fidelity error (M6 flags it).

So `Twin Peaks (HD)/Twin Peaks S01E04-E08` inherits HD (clean name), while
`Twin Peaks (HD)/Twin Peaks S00E01 (UHD)` overrides to UHD. A movie has no folder,
so its marker is always on the file — the same rule, degenerate case.

**Trade-off.** Best of both: the common single-fidelity show keeps clean,
unmarked names (no per-file clutter, **no library renaming**), while exceptions —
better *or* worse than the default — are expressed inline and **only where reality
diverges**. Once parsed into a `Disc` record's resolved `quality` field, nothing
downstream cares where the marker came from. Costs: a marker matching the folder
default is redundant (harmless; M6 treats it as a cosmetic "strip me," not an
error), and a show that drifts mostly-UHD eventually wants a manual "promote the
default" pass (rename the folder, drop the now-majority overrides) — an
optimization, never required for correctness.

### Television is a collection, not only episodic series

**Why.** The Television collection holds episodic shows **and** Television specials / **home
video** (concerts, one-off programs) **and** Television-miniseries cuts of films. Home
video is watched on a television, so it belongs with Television, not Movies. To keep one
uniform model, *everything* in a Television folder is coded `SxxEyy`; specials and home
video are filed as **Season 0** (`S00Exx`). No separate "home video" media type.

**Trade-off.** One rule covers everything and the range-existence skip works
uniformly. The cost is that genuinely non-episodic content must be assigned a
(possibly `S00`) code by hand; an uncoded disc is fidelity-flagged and always
re-rips. **Movies and Television are independent collections — quality dedup is
*within* a collection only.** A title may legitimately appear in both (a feature
cut in Movies, a different miniseries cut in Television — e.g. Fanny and Alexander,
Scenes from a Marriage); the script must never deduplicate one against the other.

### Per-disc extraction, no dedup-collapse

**Why.** Every disc of a show must be ripped; discs are not alternates of each
other. Each disc extracts to `EXTRACT_DIR/<disc-name>/`.

**Trade-off.** Straightforward, but it means the per-title dedup logic must be
bypassed for Television (it only applies *across formats of a whole show*, below).

### Deduplicate quality **per episode** (best-fidelity, union coverage)

**Why.** A show may exist in more than one fidelity (Baccano, Danger 5, Read or
Die, Twin Peaks), and — with the resolution rule above — fidelity can vary *within*
a show down to a single episode. So dedup is resolved at **episode** granularity:
for each episode, the highest resolved fidelity available across all of the show's
discs wins; the service holds the **union** of episodes, each at its best source.

This subsumes the old whole-show rule (if HD covers everything, every episode
resolves to HD and the SD discs drop out — same outcome) while also handling the
cases whole-show couldn't: a partial UHD re-release (some episodes upgrade, the
rest stay HD, **no gaps**), and the "natural duplicate" where a later UHD package
re-includes a special you already have at UHD (same episode, same fidelity, in two
discs → keep one).

**Trade-off.** More precise than whole-show and it enables fidelity **upgrades
over time** (drop in higher-fidelity volumes, re-run, only the improved episodes
re-rip). The cost is that the resolver must compare *resolved* served fidelity to
*resolved* disc fidelity per episode — which is exactly what the one resolution
rule makes possible. (The auto-upgrade workflow itself is a later milestone; see
the serving-skip note.)

### Mandate an episode range `SxxEyy-Ezz` on every disc

**Why.** The range does three jobs: (a) it makes disc names unique within a show
so outputs don't collide; (b) it states the exact set of episodes a disc covers,
which powers the serving-skip (below); and (c) it's the input *you* use for the
manual episode identification.

**Trade-off.** One more naming rule to keep. A disc with no valid range still
extracts (safe default) but can never auto-skip, and is flagged by the fidelity
lint. Today's non-conformers — `MAD_MEN_S1_D1…`, `Agent Carter … (Disc 1)`, and
the `Ga Rei Zero E01E01` typo — would always re-rip until renamed.

### Episode *mapping* is explicitly out of scope (a human job)

**Why.** `makemkvcon all` emits `title00.mkv, title01.mkv …` in disc order;
deciding *which ripped title is which episode* (`title03 → S01E06`) needs
heuristics with no canonical online source. The script will not attempt it.

**Trade-off.** The script stops at "rip the disc's titles into a folder"; you map
and rename episodes downstream. Crucially, this is **independent** of the
serving-skip — see next.

### Serving-skip by episode-range existence, not by mapping

**Why.** To decide a disc is "already done," the script needs only the *set* of
episode numbers it covers (from the range) — not the title→episode mapping. Given
a fixed Television service layout/naming convention, it checks whether every episode in
the disc's range already exists in the library:

- **all** present → skip the disc;
- **any** missing → rip the whole disc (you can't rip a partial disc).

**Trade-off.** Gets a real serving-skip without solving the mapping problem. The
dependency is the **service-side naming/layout convention**, pinned from the
captured `Service-Television.txt`:

- **Flat per-show folder**, `<Show> [(QUALITY)]/` — *no* `Season 0X/`
  subdirectories; every episode (including specials) lives directly in the show
  folder.
- **Episode filename** `<Show> SxxEyy[ <optional episode title>].<ext>` —
  zero-padded two digits, space-separated from the show name (no dash), an
  *optional* trailing episode title, and a **variable container extension**
  (`.mkv` and `.m4v` both occur).
- **Specials** use `S00Exx`, filed flat alongside regular episodes.
- The service uses the **same fidelity resolution rule** as discs: an episode's
  fidelity is its own `(Q)` marker if present, else the show-folder's marker. The
  folder marker is therefore inconsistent *by design* (`Parks and Recreation (HD)`
  has it; `Comedy Central Presents`, being single-fidelity SD with nothing to
  disambiguate, omits it).

Therefore the existence check is a **prefix glob**, not an exact-name match:
"does any file matching `<Show> SxxEyy*` (any trailing title, any video
extension) exist in the show's service folder?" — locating the show folder by
**name ignoring the quality marker**. This tolerance is essential; an
exact-filename check would spuriously re-rip every titled or `.m4v` episode.

**Fidelity-aware skip (enables upgrades).** Because served fidelity is *resolvable*
(file override, else folder default), the check is not just present/absent: a
disc's episode is satisfied only if it is served at **≥ the disc's resolved
fidelity**. If served at *lower* fidelity, the disc is an **upgrade** — re-rip,
and the new output file carries an override marker (it now differs from the folder
default). This is what makes the incremental-upgrade workflow possible without any
external state; the filesystem stays the single source of truth. *The auto-upgrade
behavior is a later milestone — the baseline skip is plain range existence — but
the resolution rule is what keeps the door open for it.*

*Open input:* whether Television has **multiple service roots** (as movies do, with a
separate `… - Anime/Rips`). The captured sample is a single root. It overlaps the
disc fixtures on **Parks and Recreation** (19 of 20 discs fully served; the disc
covering the service's missing `S06E02` correctly rips), which gives a real
end-to-end serving-skip regression (`test_television_real_fixture_serving`).

### Idempotent, incremental re-runs at **disc** granularity

**Why.** The Television workflow must mirror movies: drop more seasons/discs into a show
folder, re-run, and only the new discs rip. This is satisfied by two per-disc
checks — already-extracted (`EXTRACT_DIR/<disc-name>` exists) and already-served
(range existence, above).

**Trade-off.** Re-runs against a live, growing show folder stay cheap. Because the
skip is per-disc, episode-level dedup must be stable across re-runs: dropping in a
lower-fidelity disc for episodes already served at higher fidelity correctly does
nothing, while dropping in a *higher*-fidelity disc re-rips just those episodes
(the upgrade path).

### Move-offline is optional, not the mechanism

**Why.** Finished box sets and the Movies input were moved to offline storage once
processed. For Television the range-based serving-skip already guarantees "don't redo," so
moving discs offline is belt-and-suspenders, not required for correctness.

**Trade-off.** You may leave finished discs in place and rely on the skip, or move
them offline to shrink the working set — either works.

### Television support must not disturb the movie path

**Why.** The movie pipeline is locked by the golden regression test
(149/255/145 → 403 winners, "Nothing to do!"). Television is added as a separate path.

**Trade-off.** Additivity is guaranteed by the discriminator: today's movie
entries never enter the Television path (a movie's marker sits on a thing that *is* a
disc), so the golden test stays green by construction. Television fixtures and tests are
written alongside the Television implementation, not before.

---

## Diagnostics

### Do the work you can; report the problems you can't

**Why.** The script should never *silently* drop or mis-handle a disc it doesn't
understand. It does all the work it can (discover, dedup, rip), and accumulates a
**problems list** — one record per disc that needs human attention — which it
**reports back at the end** (and in `--dry-run`). The user reads the report and
fixes the disc (rename it, add a marker, add a range), then re-runs. This turns
silent data loss into an actionable to-do list.

**Mechanism.** A lightweight `Problem` record — `path`, `kind`, `detail` —
accumulated through the phases (mostly `discover`) and surfaced as a grouped
report. It's the inverse of the happy path: the happy path returns `Disc`s, the
problems list returns everything that *couldn't* become a clean `Disc`.

**Catalogue** (the cases to collect; burned down and reported in **M6**):

- **`unresolved-fidelity`** — a `BDMV` folder (or any disc) with no quality marker
  and no folder default, so it can't be classified. Today this is *silently
  dropped* (the `Network (1976)` case); it must instead be reported. Movies and
  Television both.
- **`unparsable-span`** — a Television disc whose name has no valid `SxxEyy[-Ezz]`
  range. It still rips (safe), but it can't participate in the range-existence
  serving-skip, so it would always re-rip; the user needs to know to add a range
  (`MAD_MEN_S1_D1`, `Agent Carter … (Disc 1)`, the `Ga Rei Zero E01E01` typo).
- **`redundant-marker`** — a per-disc quality marker matching the folder default.
  Cosmetic only; emit as a low-severity hint, not an error.
- **`episode-collision`** — two same-fidelity discs in one show share episode
  numbers. M4 keeps both (dropping one could lose distinct content), so this is
  surfaced rather than acted on. The report has caught three distinct causes:
  - *Misfiling* — distinct shows in one folder (`Read or Die (HD)` held an OVA
    *and* the TV series; `Disneyland (SD)` held two series). Fix: separate folders
    (both since corrected — the diagnostic is what surfaced them).
  - *Boundary typos* — adjacent discs with off-by-one ranges (`Battlestar Galactica`
    `S02E06-E10` / `S02E10-E13` both claim `E10`). Fix: make ranges gap-free.
  - *Audio editions* — the same discs in two audio formats (`Ghost in the Shell -
    Stand Alone Complex` `(Dolby)` / `(DTS)`). Not an error; the model has no audio
    dimension, so both are kept (don't lose the DTS audio) and flagged. Decide
    per-show whether to rip both or pick one.
- *(future, M7)* **`upgrade-available`** — an episode served below a disc's
  resolved fidelity.

**Trade-off.** A tiny amount of plumbing (thread a problems collector through the
phases) buys a script that's honest about its blind spots instead of quietly
losing discs. The report is only as useful as the `detail` messages, so each
`kind` should say *what* is wrong and *how to fix it*.
