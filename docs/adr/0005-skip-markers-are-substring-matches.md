# 5. Skip markers are loose substring matches

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

Some discs in the library should never be ripped: broken discs, fullscreen
editions, interactive discs, alternate cuts, bonus discs.

## Decision

Discs to ignore are flagged by substrings anywhere in the path: `(Broken)`,
`(Fullscreen)`, `(Interactive)`, `(Side A/B)`, `(3D)`, editions via ` Cut)` /
` Edition)` / ` Version)`, and bonus discs via the **prefix** `(Bonus Disc` (open
paren, no close), so numbered and elaborated variants (`(Bonus Disc 1)`,
`(Bonus Disc 2 - The Unseen)`) are caught alongside the bare `(Bonus Disc)`.

## Consequences

Dead simple to extend: add a string. The cost is precision: ` Cut)` matches *any*
title ending in "… Cut)", and `.iso` is matched anywhere in a path, so the rules
are blunt instruments that depend on naming not colliding with them.

The `(Bonus Disc` prefix also *fixes a latent bug*: a bonus disc's name strips to
the same key as its feature (e.g. `Citizen Kane (1941) … (Bonus Disc 1)` →
`Citizen Kane (1941)`), so the old exact `(Bonus Disc)` match let a numbered bonus
disc collide with (and, depending on `listdir` order, overwrite) the feature.
Skipping it removes the collision while leaving the deduped winner set unchanged.
