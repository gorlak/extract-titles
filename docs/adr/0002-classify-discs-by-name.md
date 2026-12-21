# 2. Classify discs by name, never by probing contents

- **Status:** Accepted
- **Date:** 2026-06-23

## Context

The disc library is large, and the script runs often. Opening each disc, or running
`makemkvcon` to inspect its titles, would be slow and would make the script hard to
test without real discs.

## Decision

Discovery is a pure walk of the directory tree (`os.listdir` / `isdir` / `isfile`)
plus substring checks on path names. It never opens a disc or runs `makemkvcon` to
inspect titles.

## Consequences

Fast, dependency-free, and trivial to test (an empty skeleton filesystem
reproduces real behavior). The cost is that **everything rides on disciplined
naming**: a mis-named disc is misclassified, and substring matching can over-match
(see [ADR-0005](0005-skip-markers-are-substring-matches.md)).
[ADR-0021](0021-diagnostics-report-problems.md) reports the naming failures it can
detect.
