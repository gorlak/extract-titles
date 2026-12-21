# Architecture decision records

Why `extract_titles.py` works the way it does, one decision per file. See
[ADR-0001](0001-record-architecture-decisions.md) for the format; 0002–0021 were
migrated from the former `DECISIONS.md`.

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted; amended 2026-12-21 |
| [0002](0002-classify-discs-by-name.md) | Classify discs by name, never by probing contents | Accepted |
| [0003](0003-quality-marker-on-disc-entry.md) | Quality marker `(UHD)` / `(HD)` / `(SD)` on the disc entry | Accepted |
| [0004](0004-one-winner-per-movie.md) | One winner per movie, deduplicated UHD > HD > SD | Accepted |
| [0005](0005-skip-markers-are-substring-matches.md) | Skip markers are loose substring matches | Accepted |
| [0006](0006-normalize-criterion-collection.md) | `(Criterion Collection)` is normalized out of the title key | Accepted |
| [0007](0007-idempotent-incremental-reruns.md) | Idempotent, incremental re-runs | Accepted |
| [0008](0008-safety-never-delete.md) | Safety: never delete; extract to `.temp` then rename; preview with `--dry-run` | Accepted; amended 2026-06-23 (M2) |
| [0009](0009-discs-directory-and-relative-paths.md) | Discs directory defaults to the current directory (relative paths) | Accepted; amended 2026-06-23 (M1, M2) |
| [0010](0010-show-is-a-separate-extraction-unit.md) | A show is a different extraction unit than a movie | Accepted |
| [0011](0011-fidelity-folder-default-with-override.md) | Fidelity = show-folder default + optional per-item override | Accepted |
| [0012](0012-television-is-a-collection.md) | Television is a collection, not only episodic series | Accepted |
| [0013](0013-per-disc-extraction.md) | Per-disc extraction, no dedup-collapse | Accepted |
| [0014](0014-per-episode-dedup.md) | Deduplicate quality per episode (best fidelity, union coverage) | Accepted |
| [0015](0015-mandate-episode-range.md) | Mandate an episode range `SxxEyy-Ezz` on every disc | Accepted |
| [0016](0016-episode-mapping-out-of-scope.md) | Episode mapping is out of scope (a human job) | Superseded by ADR-0022 |
| [0017](0017-serving-skip-by-range-existence.md) | Serving-skip by episode-range existence, not by mapping | Accepted |
| [0018](0018-television-reruns-at-disc-granularity.md) | Idempotent, incremental Television re-runs at disc granularity | Accepted |
| [0019](0019-move-offline-is-optional.md) | Move-offline is optional, not the mechanism | Accepted |
| [0020](0020-television-must-not-disturb-movies.md) | Television support must not disturb the movie path | Accepted |
| [0021](0021-diagnostics-report-problems.md) | Do the work you can; report the problems you can't | Accepted |
| [0022](0022-identify-episodes-by-corroborating-evidence.md) | Identify episodes by corroborating evidence | Proposed |
| [0023](0023-name-the-movie-feature-after-ripping.md) | Name the movie feature after ripping | Proposed |
