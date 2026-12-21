# 12. Television is a collection, not only episodic series

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

The Television collection holds episodic shows **and** Television specials and
**home video** (concerts, one-off programs) **and** Television-miniseries cuts of
films. Home video is watched on a television, so it belongs with Television, not
Movies.

## Decision

To keep one uniform model, *everything* in a Television folder is coded `SxxEyy`;
specials and home video are filed as **Season 0** (`S00Exx`). There is no separate
"home video" media type.

**Movies and Television are independent collections; quality dedup is *within* a
collection only.** A title may legitimately appear in both (a feature cut in
Movies, a different miniseries cut in Television, e.g. Fanny and Alexander, Scenes
from a Marriage); the script never deduplicates one against the other.

## Consequences

One rule covers everything, and the range-existence skip
([ADR-0017](0017-serving-skip-by-range-existence.md)) works uniformly. The cost is
that genuinely non-episodic content must be assigned a (possibly `S00`) code by
hand; an uncoded disc is flagged and always re-rips.
