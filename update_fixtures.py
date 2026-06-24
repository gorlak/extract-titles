#!/usr/bin/env python3
"""Regenerate the test fixtures from the live disc + service trees.

Disc trees are *pruned* (title dirs + their BDMV/VIDEO_TS marker dir + .iso files
only) to stay small and git-friendly -- see TESTING.md. Service trees are kept
whole, since the .mkv listing is the data the serving-skip checks against.

Runs from any working directory (paths are resolved relative to this file).
Requires GNU find (for -printf), matching how the fixtures were first captured.
"""

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent
FIXTURES = REPO / "tests" / "fixtures"

# (source directory, fixture filename, prune?)
CAPTURES = [
    ("/mnt/your-discs/Television",                 "Discs-Television.txt",   True),
    ("/mnt/your-media/Media/Video/Television/Rips", "Service-Television.txt", False),
]


def listing(src: Path) -> list[str]:
    """Reproduce `cd <src> && find . -printf '%y\\t%p\\n' | sort`.

    Running find with cwd=src yields '.'-relative paths (e.g. './Show (HD)'),
    matching the committed fixtures. Sorting strings puts all 'd' lines before
    'f' lines, exactly as `find | sort` does.
    """
    out = subprocess.run(
        ["find", ".", "-printf", r"%y\t%p\n"],
        cwd=src, check=True, capture_output=True, text=True,
    )
    rows = (line for line in out.stdout.splitlines() if not _is_noise(line))
    return sorted(rows)


def _is_noise(line: str) -> bool:
    """Drop macOS turds (.DS_Store) so they never reach the fixtures."""
    path = line.split("\t", 1)[-1]
    return os.path.basename(path) == ".DS_Store"


def prune_discs(rows: list[str]) -> list[str]:
    """Keep title dirs, their BDMV/VIDEO_TS marker, and .iso files; drop
    everything strictly *inside* a recognized disc (the script never reads it)."""
    roots = set()
    for line in rows:
        kind, path = line.split("\t", 1)
        if kind == "d":
            for marker in ("/BDMV", "/VIDEO_TS"):
                if path.endswith(marker):
                    roots.add(path[: -len(marker)])

    kept = []
    for line in rows:
        path = line.split("\t", 1)[1]
        inside_disc = any(
            path.startswith(r + "/") and path not in (r + "/BDMV", r + "/VIDEO_TS")
            for r in roots
        )
        if not inside_disc:
            kept.append(line)
    return kept


def capture(src: str, name: str, prune: bool) -> None:
    source = Path(src)
    if not source.is_dir():
        sys.exit(f"ERROR: source not found (is it mounted?): {source}")

    rows = listing(source)
    if prune:
        rows = prune_discs(rows)
    if not rows:
        sys.exit(f"ERROR: empty listing for {source} -- refusing to overwrite {name}")

    dst = FIXTURES / name
    tmp = dst.with_name(dst.name + ".tmp")
    tmp.write_text("\n".join(rows) + "\n")
    tmp.replace(dst)  # atomic; never clobbers a good fixture on partial failure
    print(f"wrote {len(rows):6d} lines  ->  {name}")


def main() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for src, name, prune in CAPTURES:
        capture(src, name, prune)


if __name__ == "__main__":
    main()
