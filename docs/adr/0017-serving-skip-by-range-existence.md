# 17. Serving-skip by episode-range existence, not by mapping

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

To decide a Television disc is "already done," the script needs only the *set* of
episode numbers it covers (from its range,
[ADR-0015](0015-mandate-episode-range.md)), not the title → episode mapping.

## Decision

Given a fixed Television service layout and naming convention, the script checks
whether every episode in the disc's range already exists in the library:

- **all** present → skip the disc;
- **any** missing → rip the whole disc (you can't rip a partial disc).

The service-side convention, pinned from the captured `Service-Television.txt`:

- **Flat per-show folder**, `<Show> [(QUALITY)]/`: *no* `Season 0X/`
  subdirectories; every episode (including specials) lives directly in the show
  folder.
- **Episode filename** `<Show> SxxEyy[ <optional episode title>].<ext>`:
  zero-padded two digits, space-separated from the show name (no dash), an
  *optional* trailing episode title, and a **variable container extension**
  (`.mkv` and `.m4v` both occur).
- **Specials** use `S00Exx`, filed flat alongside regular episodes.
- The service uses the **same fidelity resolution rule** as discs
  ([ADR-0011](0011-fidelity-folder-default-with-override.md)): an episode's
  fidelity is its own `(Q)` marker if present, else the show folder's marker. The
  folder marker is therefore inconsistent *by design* (`Parks and Recreation (HD)`
  has it; `Comedy Central Presents`, being single-fidelity SD with nothing to
  disambiguate, omits it).

So the existence check is a **prefix glob**, not an exact-name match: "does any
file matching `<Show> SxxEyy*` (any trailing title, any video extension) exist in
the show's service folder?", locating the show folder by **name ignoring the
quality marker**, and requiring a non-digit after the code so `S01E01` doesn't
match `S01E010`. Service roots are listed in `television_service_dirs`.

## Consequences

A real serving-skip without solving the mapping problem. This tolerance is
essential: an exact-filename check would spuriously re-rip every titled or `.m4v`
episode. The captured service sample overlaps the disc fixtures on **Parks and
Recreation** (19 of 20 discs fully served; the disc covering the service's missing
`S06E02` correctly rips), which gives a real end-to-end regression
(`test_television_real_fixture_serving`).

**Fidelity-aware skip (enables upgrades).** Because served fidelity is
*resolvable* (file override, else folder default), the check could be more than
present/absent: a disc's episode would be satisfied only if served at **≥ the
disc's resolved fidelity**. If served at *lower* fidelity, the disc is an
**upgrade**: re-rip, and the new output carries an override marker. That makes an
incremental-upgrade workflow possible without external state; the filesystem stays
the single source of truth. The shipped skip is plain range existence; the
fidelity-aware version is the deferred M7.
