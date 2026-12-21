# 1. Record architecture decisions

- **Status:** Accepted
- **Date:** 2026-12-20

## Context

Design rationale used to live in a single `DECISIONS.md`, one *Decision → Why →
Trade-off* entry per rule. That kept the reasoning, but it couldn't record that a
decision had been **reversed or amended**: changing your mind meant rewriting the
old entry, which loses the history of why it was once right.

## Decision

Record each architecturally significant decision as a numbered Architecture
Decision Record (ADR) in `docs/adr/`, named `NNNN-short-title.md`, with:

- **Status** — `Proposed`, `Accepted`, `Superseded by ADR-NNNN`, or `Amended`
  (with a note saying what changed and when);
- **Date** — when the decision was made (migrated entries carry the date they were
  first recorded);
- **Context** — the forces at play (the old *Why*);
- **Decision** — what we do;
- **Consequences** — what follows, good and bad (the old *Trade-off*).

ADRs are not edited to reverse them. A new ADR supersedes an old one, and the old
one's status points forward. Small factual corrections (a flag renamed, a default
flipped) are made in place and noted in the status.

`DECISIONS.md` was migrated into ADRs 0002–0021, in its original order, and
removed. [`README.md`](README.md) in this folder is the index.

## Consequences

Reversals keep their history, and each decision can be linked on its own. The cost
is more files and keeping the index up to date.
