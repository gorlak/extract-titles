#!/usr/bin/env python3

import argparse
import os
import subprocess
import time
from dataclasses import dataclass
from enum import Enum

# Path to your makemkvcon executable
MAKEMKVCON = "/usr/bin/makemkvcon"   # adjust this path if needed

# Input folder containing your .iso files and BDMV folders
BACKUP_DIR = "."

# Output folder for extracted files
EXTRACT_DIR = "/mnt/your-media/Temp"

# Output folder for titles being served (to skip extraction)
SERVICE_DIRS = [
    "/mnt/your-media/Media/Video/Movies/Rips",
    "/mnt/your-media/Media/Video/Movies - Anime/Rips",
]


# --------------------------------------------------------------------------- #
# Model
# --------------------------------------------------------------------------- #
class Quality(Enum):
    UHD = "UHD"
    HD = "HD"
    SD = "SD"


# Deduplication priority, best first.
QUALITY_PRIORITY = (Quality.UHD, Quality.HD, Quality.SD)


class Media(Enum):
    MOVIE = "movie"
    TELEVISION = "television"


@dataclass(frozen=True)
class Disc:
    """A single extraction unit discovered on disk."""
    source: str        # path fed to makemkvcon (.iso file, VIDEO_TS dir, or BDMV dir)
    name: str          # output basename, e.g. "Alien (1979) (UHD)"
    quality: Quality
    key: str           # deduplication key (the title, format markers stripped)
    media: Media = Media.MOVIE
    span: object = None  # reserved for Television (episode range)


@dataclass(frozen=True)
class Job:
    """A disc that survived planning and will actually be ripped."""
    source: str
    out_dir: str
    name: str


# --------------------------------------------------------------------------- #
# makemkvcon
# --------------------------------------------------------------------------- #
def makemkvcon(input_path, output_path, dry_run):
    """
    Calls makemkvcon to extract all titles from an input ISO/BDMV into output_path.
    """
    # makemkvcon syntax:
    #   makemkvcon mkv iso:/path/to/file.iso all /path/to/output
    #   makemkvcon mkv file:/path/to/BDMV all /path/to/output

    if input_path.lower().endswith(".iso"):
        source = f"iso:{input_path}"
    else:
        source = f"file:{input_path}"

    temp_path = output_path + '.temp'
    if os.path.isdir(temp_path):
        print(f"Skipping extraction of {input_path} since temp folder {temp_path} exists! This script doesn't delete files by policy (to prevent bugs from deleting files). Please delete the temp folder manually.")
        return

    args = [MAKEMKVCON, "mkv", source, "all", temp_path]
    if dry_run:
        print(f"  would run: {' '.join(args)}")
        return

    print(f"Running: {' '.join(args)}")

    # exist_ok=False because we only re-extract if it's missing
    os.makedirs(temp_path)

    # run makemkvcon
    subprocess.run(args, check=True)

    # give the filesystem some time to settle
    time.sleep(10)

    # rename temp_path to output_path
    os.rename(temp_path, output_path)


# --------------------------------------------------------------------------- #
# Title-name normalization
# --------------------------------------------------------------------------- #
collection_strings = [
    " (Criterion Collection)"
]


def sanitize_title(title):
    for collection in collection_strings:
        index = title.find(collection)
        if index != -1:
            return title[:index] + title[index + len(collection):]
    return title


# Substrings that mark a disc to skip entirely (and not recurse into).
SKIP_MARKERS = (
    "(Broken)",
    "(Bonus Disc",      # prefix: also matches "(Bonus Disc 1)", "(Bonus Disc 2 - ...)"
    "(Fullscreen)",
    "(Interactive)",
    "(Side A)",
    "(Side B)",
    "(3D)",
    " Cut)",
    " Edition)",
    " Version)",
)


def _is_skipped(path):
    return any(marker in path for marker in SKIP_MARKERS)


# --------------------------------------------------------------------------- #
# 1. Discovery
# --------------------------------------------------------------------------- #
def _classify(path):
    """Classify a directory entry.

    Returns a ``Disc`` if it is a recognized disc, the sentinel ``_SKIP`` if it
    is a disc to ignore (don't recurse), or ``None`` if it isn't a disc (the
    caller should recurse into it if it's a directory).
    """
    if _is_skipped(path):
        return _SKIP

    if os.path.isdir(os.path.join(path, "BDMV")):
        if "(UHD)" in path:
            quality, marker = Quality.UHD, "(UHD)"
        elif "(HD)" in path:
            quality, marker = Quality.HD, "(HD)"
        else:
            return None  # BDMV folder with no quality marker: not classified
        key = sanitize_title(path[:path.find(marker)].strip())
        return Disc(
            source=os.path.join(path, "BDMV"),
            name=os.path.basename(path),
            quality=quality,
            key=key,
        )

    if ".iso" in path:
        key = path.removesuffix(".iso")
        if "(SD)" in key:
            key = key[:key.find("(SD)")].strip()
        key = sanitize_title(key)

        # Resolve the makemkvcon source: an .iso file is fed directly; an
        # unpacked DVD folder named "*.iso" is fed via its VIDEO_TS directory.
        source = path
        video_ts = os.path.join(path, "VIDEO_TS")
        if os.path.isdir(path) and os.path.isdir(video_ts):
            source = video_ts
        return Disc(
            source=source,
            name=os.path.basename(path).removesuffix(".iso"),
            quality=Quality.SD,
            key=key,
        )

    return None


_SKIP = object()  # sentinel: a disc to ignore, don't recurse into it


def discover(root):
    """Walk ``root`` and return every discovered ``Disc``."""
    discs = []
    _discover_dir(root, discs)
    return discs


def _discover_dir(path, discs):
    for name in sorted(os.listdir(path)):
        if name.startswith("."):
            continue
        child = os.path.join(path, name)
        result = _classify(child)
        if result is _SKIP:
            continue
        if result is not None:
            discs.append(result)
            continue
        if os.path.isdir(child):
            _discover_dir(child, discs)


# --------------------------------------------------------------------------- #
# 2. Deduplication (highest quality wins, one per title)
# --------------------------------------------------------------------------- #
def deduplicate(discs):
    """Collapse same-title discs across formats, preferring UHD > HD > SD."""
    by_quality = {q: {} for q in QUALITY_PRIORITY}
    for disc in discs:
        by_quality[disc.quality][disc.key] = disc  # last wins within a quality

    winners = {}
    for quality in QUALITY_PRIORITY:
        for key, disc in by_quality[quality].items():
            winners.setdefault(key, disc)
    return list(winners.values())


# --------------------------------------------------------------------------- #
# 3. Planning (drop already-extracted / already-served)
# --------------------------------------------------------------------------- #
def plan(discs, extract_dir, service_dirs):
    """Turn deduplicated discs into the jobs that still need ripping."""
    jobs = []
    for disc in sorted(discs, key=lambda d: d.name):
        out_dir = os.path.join(extract_dir, disc.name)
        if os.path.isdir(out_dir):
            continue  # already extracted
        served = any(
            os.path.isfile(os.path.join(srv, disc.name + ".mkv"))
            for srv in service_dirs
        )
        if served:
            continue
        jobs.append(Job(source=disc.source, out_dir=out_dir, name=disc.name))
    return jobs


# --------------------------------------------------------------------------- #
# 4. Execution
# --------------------------------------------------------------------------- #
def execute(jobs, dry_run):
    count = len(jobs)
    for index, job in enumerate(jobs, start=1):
        try:
            print(f"{index} of {count}: Extract {job.name} from {job.source}")
            makemkvcon(job.source, job.out_dir, dry_run)
        except subprocess.CalledProcessError as e:
            print(f"Error extracting {job.name}: {e}")
    if not jobs:
        print("Nothing to do!")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Extract titles from disc backups (ISO / BDMV) with makemkvcon.",
    )
    parser.add_argument(
        "-n", "--dry-run",
        action="store_true",
        help="preview what would be extracted without running makemkvcon",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    os.makedirs(EXTRACT_DIR, exist_ok=True)
    discs = discover(BACKUP_DIR)
    winners = deduplicate(discs)
    jobs = plan(winners, EXTRACT_DIR, SERVICE_DIRS)
    execute(jobs, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
