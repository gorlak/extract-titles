# 10. A show is a different extraction unit than a movie

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

Television introduces axes movies don't have: a **show** contains **multiple
discs**, and each disc holds **multiple episodes**.

Movies are "one disc → one title → one output, dedup to one winner." Television is
"one show → N discs → each disc → many episodes." Reusing the movie dedup-collapse
is actively wrong: pointed at the Television tree, the movie-only script collapsed
every disc of a show to a single key and they overwrote each other (Chernobyl kept
1 of 2 discs, Loki 1 of 4, merging seasons).

## Decision

Television gets its own discovery and extraction path. Discriminator: a marked
entry that *is itself* a disc (BDMV/`.iso`) → movie; a marked **folder whose
children are discs** → show.

## Consequences

The two paths stay cleanly separated, and the movie path is untouched
([ADR-0020](0020-television-must-not-disturb-movies.md)).
