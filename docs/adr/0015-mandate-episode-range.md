# 15. Mandate an episode range `SxxEyy-Ezz` on every disc

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

Television disc names need to be unique within a show, and the script needs to
know what each disc contains without opening it
([ADR-0002](0002-classify-discs-by-name.md)).

## Decision

Every Television disc name carries an episode range `SxxEyy-Ezz` (or a single
`SxxEyy`). The range does three jobs:

1. it makes disc names unique within a show, so outputs don't collide;
2. it states the exact set of episodes a disc covers, which powers the
   serving-skip ([ADR-0017](0017-serving-skip-by-range-existence.md));
3. it's the candidate set for episode identification
   ([ADR-0022](0022-identify-episodes-by-corroborating-evidence.md)).

## Consequences

One more naming rule to keep. A disc with no valid range still extracts (safe
default) but can never auto-skip, and is reported as `unparsable-span`. Known
non-conformers (`MAD_MEN_S1_D1…`, `Agent Carter … (Disc 1)`, the
`Ga Rei Zero E01E01` typo) always re-rip until renamed.
