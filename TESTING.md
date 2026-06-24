# Testing

## Recommended directory representation

The script only ever inspects the filesystem **structurally** — it calls
`os.listdir`, `os.path.isdir`, and `os.path.isfile`, and matches on path
**names**. It never opens a disc or reads file contents. That means a test
fixture doesn't need any real media; it only needs to reproduce the **shape** of
a library: which paths exist, and which are directories vs. files.

The best representation is a **typed path listing** — one line per path,
prefixed with its type — captured with `find`:

```bash
find . -printf '%y\t%p\n' | sort > tests/fixtures/library.txt
```

`%y` is the entry type (`d` = directory, `f` = file), `%p` is the path. Example
fixture (`tests/fixtures/library.txt`):

```
d	.
d	./Blade Runner (UHD)
d	./Blade Runner (UHD)/BDMV
d	./Blade Runner (HD)
d	./Blade Runner (HD)/BDMV
f	./The Thing (SD).iso
d	./Akira (Broken) (HD)
d	./Akira (Broken) (HD)/BDMV
```

### Why this format

- **Faithful** — `find` captures the full recursive tree, and `%y` records the
  one distinction the script actually cares about (dir vs. file). An `ls -R` or
  plain `ls` dump loses the dir/file type and is awkward to parse.
- **Authorable** — you can generate one from your real library
  (`find /path/to/library -printf '%y\t%p\n'`) to lock in a regression
  fixture, or hand-write small ones for targeted cases.
- **Reconstructable** — a test can rebuild an empty skeleton of the tree in a
  `tmp_path`: `mkdir` for each `d`, `touch` for each `f`. Empty dirs and files
  are enough because the script never reads contents.
- **Readable in diffs** — sorted text lines review cleanly in PRs.

### Reconstruction helper (sketch)

```python
from pathlib import Path

def build_library(listing: str, root: Path) -> Path:
    """Materialize an empty skeleton from a `find -printf '%y\\t%p\\n'` listing."""
    for line in listing.strip().splitlines():
        kind, rel = line.split("\t", 1)
        target = root / rel
        if kind == "d":
            target.mkdir(parents=True, exist_ok=True)
        else:  # "f"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.touch()
    return root
```

A test then points the script at `root` and asserts on the discovered/queued
titles.

## How the tests drive the real code

The tests import the module fresh per test and monkeypatch the config constants
(`BACKUP_DIR`, `SERVICE_DIRS`, `TELEVISION_SERVICE_DIRS`, `EXTRACT_DIR`) to point
at throwaway `tmp_path` directories, then call the real phases — `discover()`,
`deduplicate()`, or `main(["--dry-run"])`. `--dry-run` keeps `main()`
side-effect-free (it prints the planned `Extract …` lines but never invokes
`makemkvcon`); a separate `subprocess`-mocked test covers the real `makemkvcon`
argv. The pipeline is `discover → deduplicate → plan → execute`, each a pure
function over a list of `Disc` records.

Coverage:

- **`test_golden_nothing_to_do`** — the headline regression. Reconstructs the
  real "up to date" library (`Discs-Movies.txt`) plus both service dirs and
  asserts `main()` rips nothing. Exercises classification, skip markers, dedup,
  and the already-serving skip together.
- **`test_golden_discovery_counts`** — pins the discovered/deduped counts
  (149 UHD / 255 HD / 145 SD → 403 winners) so a classification regression is
  caught explicitly.
- per-marker skip tests, UHD>HD>SD dedup, `(Criterion Collection)` key
  normalization, and the already-extracted / already-serving skips.

Behavior that isn't built yet (the unmarked-`BDMV` warning, `(SD)` synthesis for
`.iso`) is specified in `TODO.md`; its tests will be written alongside the
implementation, not before.

## Running

```bash
python3 -m pytest tests/ -v
```

(Requires `pytest`; on Debian/Ubuntu: `sudo apt install python3-pytest`.)

## Layout

```
tests/
├── fixtures/
│   ├── Discs-Movies.txt         # pruned snapshot of the input disc library
│   ├── Discs-Television.txt     # pruned snapshot of the Television disc library
│   ├── Service-Movies.txt       # served titles -> Movies/Rips
│   └── Service-Movies-Anime.txt # served titles -> Movies - Anime/Rips
└── test_extract_titles.py
```

The `Discs-*.txt` fixtures are **pruned**: only title folders, their
`BDMV/`/`VIDEO_TS/` marker dir, and `.iso` files are kept — the per-disc
internals the script never reads are dropped (272k → ~1.2k lines for Movies).
Regenerate from a fresh `find` capture with the same pruning rule if the library
changes.
