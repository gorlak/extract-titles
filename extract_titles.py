#!/usr/bin/env python3

import argparse
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from enum import Enum

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
@dataclass
class Config:
    extract_dir: str
    movie_service_dirs: list
    television_service_dirs: list
    makemkvcon_path: str = "/usr/bin/makemkvcon"


def load_config(path=None):
    """Load config.yaml (next to this script) into a Config, or exit with a clear error."""
    import yaml
    if path is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.yaml")
    try:
        with open(path) as f:
            data = yaml.safe_load(f) or {}
    except FileNotFoundError:
        sys.exit(
            f"ERROR: config file not found: {path}\n"
            f"       Copy config.yaml.example to config.yaml and fill in your paths."
        )
    required = ("extract_dir", "movie_service_dirs", "television_service_dirs")
    missing = [k for k in required if k not in data]
    if missing:
        sys.exit(f"ERROR: config.yaml is missing required keys: {', '.join(missing)}")
    return Config(
        extract_dir=data["extract_dir"],
        movie_service_dirs=data["movie_service_dirs"] or [],
        television_service_dirs=data["television_service_dirs"] or [],
        **( {"makemkvcon_path": data["makemkvcon_path"]} if "makemkvcon_path" in data else {} ),
    )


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
class EpisodeRange:
    """The episodes a single Television disc covers, e.g. S01E04-E07."""
    season: int
    start: int
    end: int           # == start for a single-episode disc

    def episodes(self):
        """(season, episode) pairs covered, inclusive."""
        return [(self.season, e) for e in range(self.start, self.end + 1)]


@dataclass(frozen=True)
class Disc:
    """A single extraction unit discovered on disk."""
    source: str        # path fed to makemkvcon (.iso file, VIDEO_TS dir, or BDMV dir)
    name: str          # output basename: movie "Alien (1979) (UHD)" / Television disc "Chernobyl S01E01-E03"
    quality: Quality   # RESOLVED: own marker if present, else show-folder default
    key: str           # deduplication key: movie title, or show title
    media: Media = Media.MOVIE
    span: EpisodeRange = None      # Television only; None if the name has no parsable range
    show: str = None               # Television only; the show-folder basename, e.g. "Chernobyl (UHD)"


@dataclass(frozen=True)
class Job:
    """A disc that survived planning and will actually be ripped."""
    source: str
    out_dir: str
    name: str


@dataclass(frozen=True)
class Problem:
    """A disc the script couldn't fully handle; reported for the user to fix.

    The script does all the work it can and never silently drops a disc — it
    collects these and prints a report (see report_problems / docs/adr/0021).
    """
    path: str      # which disc needs attention
    kind: str      # 'unresolved-fidelity' | 'unparsable-span' | 'redundant-marker' | 'episode-collision'
                   # | 'extract-failed' | 'stale-temp'
    detail: str    # what's wrong and how to fix it


# Problem kinds meaning a queued rip didn't complete; main() exits non-zero.
INCOMPLETE_KINDS = ("extract-failed", "stale-temp")


# --------------------------------------------------------------------------- #
# makemkvcon
# --------------------------------------------------------------------------- #
def makemkvcon(input_path, output_path, dry_run, makemkvcon_path):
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
        # Left by an earlier rip; never delete it, so the caller reports it.
        raise FileExistsError(temp_path)

    args = [makemkvcon_path, "mkv", source, "all", temp_path]
    if dry_run:
        print(f"  would run: {' '.join(args)}")
        return

    print(f"Running: {' '.join(args)}")

    # exist_ok=False because we only re-extract if it's missing
    os.makedirs(temp_path)

    # run makemkvcon
    try:
        subprocess.run(args, check=True)
    except (subprocess.CalledProcessError, OSError):
        _remove_if_empty(temp_path)
        raise

    # give the filesystem some time to settle
    time.sleep(10)

    # rename temp_path to output_path
    os.rename(temp_path, output_path)


def _remove_if_empty(path):
    """Remove a failed rip's .temp folder, but only if makemkvcon wrote nothing
    into it.

    This is a deliberate exception to "never delete anything" (ADR-0008). A rip
    that fails before writing anything (e.g. makemkvcon can't start) would
    otherwise leave an empty .temp folder that blocks every retry as stale-temp.
    os.rmdir refuses a non-empty folder, so partial rip output is never deleted.
    """
    if os.path.isdir(path) and not os.listdir(path):
        os.rmdir(path)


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
def _classify(path, problems):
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
            # A BDMV folder is a disc, but with no marker we can't classify it.
            # Don't silently drop it — report it (the Network (1976) case).
            problems.append(Problem(
                path=path, kind="unresolved-fidelity",
                detail="BDMV disc has no (UHD)/(HD)/(SD) marker; add one so it can be classified.",
            ))
            return _SKIP  # reported; don't recurse into BDMV internals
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


def discover(root, problems=None):
    """Walk ``root`` and return every discovered ``Disc``.

    Pass a list as ``problems`` to collect discs that need attention (see
    ``Problem`` / ``report_problems``); omit it to ignore diagnostics.
    """
    discs = []
    _discover_dir(root, discs, problems if problems is not None else [])
    return discs


def _discover_dir(path, discs, problems):
    for name in sorted(os.listdir(path)):
        if name.startswith("."):
            continue
        child = os.path.join(path, name)
        result = _classify(child, problems)
        if result is _SKIP:
            continue
        if result is not None:
            discs.append(result)  # a movie disc
            continue
        if os.path.isdir(child):
            if _is_show_folder(child):
                _discover_show(child, discs, problems)  # a Television show
            else:
                _discover_dir(child, discs, problems)


# --------------------------------------------------------------------------- #
# 1b. Television discovery
#
# A *show folder* carries a quality marker and contains discs as children (vs a
# movie, where the marked entry *is* the disc). Each child disc inherits the show
# folder's quality unless it carries its own marker (the resolution rule), and its
# SxxEyy[-Ezz] episode range is parsed from its name.
# --------------------------------------------------------------------------- #
_SPAN_RE = re.compile(r"S(\d+)E(\d+)(?:-E(\d+))?")
_QUALITY_MARKERS = (("(UHD)", Quality.UHD), ("(HD)", Quality.HD), ("(SD)", Quality.SD))


def _marker_quality(name):
    """The quality a name's own marker denotes, or None if it has no marker."""
    for marker, quality in _QUALITY_MARKERS:
        if marker in name:
            return quality
    return None


def _strip_quality(name):
    """Remove a trailing-ish quality marker from a name (for the show key)."""
    for marker, _ in _QUALITY_MARKERS:
        i = name.find(marker)
        if i != -1:
            return (name[:i] + name[i + len(marker):]).strip()
    return name.strip()


def _parse_span(name):
    """Parse an SxxEyy[-Ezz] episode range from a disc name, or None."""
    m = _SPAN_RE.search(name)
    if not m:
        return None
    start = int(m.group(2))
    end = int(m.group(3)) if m.group(3) else start
    return EpisodeRange(season=int(m.group(1)), start=start, end=end)


def _is_disc(path):
    """True if ``path`` is itself a rip-able disc (BDMV folder or .iso file/dir)."""
    return os.path.isdir(os.path.join(path, "BDMV")) or path.endswith(".iso")


def _is_show_folder(path):
    """A folder with a quality marker whose children include at least one disc."""
    if _marker_quality(os.path.basename(path)) is None:
        return False
    for name in os.listdir(path):
        if name.startswith("."):
            continue
        if _is_disc(os.path.join(path, name)):
            return True
    return False


def _discover_show(show_path, discs, problems):
    show_folder = os.path.basename(show_path)              # "Chernobyl (UHD)"
    folder_quality = _marker_quality(show_folder)
    show_key = sanitize_title(_strip_quality(show_folder))  # "Chernobyl"
    for name in sorted(os.listdir(show_path)):
        if name.startswith("."):
            continue
        child = os.path.join(show_path, name)
        if _is_skipped(child):
            continue
        disc = _classify_tv_disc(child, show_folder, folder_quality, show_key, problems)
        if disc is not None:
            discs.append(disc)
            continue
        # Non-disc child of a show (e.g. an "Extras/" subfolder) — recurse.
        # TODO(M6+): content nested inside a show is still classified by the movie
        # path here; a stray non-bonus .iso under a show would be mis-typed.
        if os.path.isdir(child):
            _discover_dir(child, discs, problems)


def _classify_tv_disc(child, show_folder, folder_quality, show_key, problems):
    """Build a Television ``Disc`` for a show's child, or None if it isn't a disc."""
    disc_name = os.path.basename(child)
    if os.path.isdir(os.path.join(child, "BDMV")):
        source = os.path.join(child, "BDMV")
        out_name = disc_name
    elif child.endswith(".iso"):
        source = child
        video_ts = os.path.join(child, "VIDEO_TS")
        if os.path.isdir(child) and os.path.isdir(video_ts):
            source = video_ts
        out_name = disc_name.removesuffix(".iso")
    else:
        return None

    span = _parse_span(disc_name)
    if span is None:
        problems.append(Problem(
            path=child, kind="unparsable-span",
            detail="no SxxEyy[-Ezz] episode range in the name; add one so the disc "
                   "can be skipped once its episodes are served.",
        ))
    own = _marker_quality(disc_name)
    if own is not None and own is folder_quality:
        problems.append(Problem(
            path=child, kind="redundant-marker",
            detail=f"per-disc ({own.value}) marker matches the show-folder default; "
                   "it can be removed (cosmetic).",
        ))

    return Disc(
        source=source,
        name=out_name,
        quality=own or folder_quality,   # resolution rule
        key=show_key,
        media=Media.TELEVISION,
        span=span,
        show=show_folder,
    )


# --------------------------------------------------------------------------- #
# 2. Deduplication
# --------------------------------------------------------------------------- #
def deduplicate(discs, problems=None):
    """Movies: one winner per title (UHD>HD>SD). Television: per-episode best
    fidelity (M4). Movies and Television never deduplicate against each other."""
    movies = [d for d in discs if d.media is Media.MOVIE]
    television = [d for d in discs if d.media is Media.TELEVISION]
    return _dedup_movies(movies) + _dedup_television(
        television, problems if problems is not None else [])


def _dedup_movies(discs):
    """Collapse same-title discs across formats, preferring UHD > HD > SD."""
    by_quality = {q: {} for q in QUALITY_PRIORITY}
    for disc in discs:
        by_quality[disc.quality][disc.key] = disc  # last wins within a quality

    winners = {}
    for quality in QUALITY_PRIORITY:
        for key, disc in by_quality[quality].items():
            winners.setdefault(key, disc)
    return list(winners.values())


_QUALITY_RANK = {q: i for i, q in enumerate(reversed(QUALITY_PRIORITY))}  # UHD high


def _dedup_television(discs, problems):
    """Per-episode best fidelity with union coverage, resolved per show.

    For each show, take discs high-fidelity first and keep a disc iff it is the
    best available source for at least one episode it covers; discs wholly
    superseded by higher-fidelity coverage are dropped. Discs with no parsable
    span can't be reasoned about, so they are always kept (and flagged in M6).
    """
    by_show = {}
    for disc in discs:
        by_show.setdefault(disc.key, []).append(disc)

    kept = []
    for show_discs in by_show.values():
        _flag_episode_collisions(show_discs, problems)
        kept.extend(_dedup_show(show_discs))
    return kept


def _flag_episode_collisions(show_discs, problems):
    """Two same-fidelity discs in one show sharing episode numbers may be distinct
    content (an OVA + a series, both S01). Dedup keeps both; flag them so the user
    can renumber one or delete a genuine duplicate."""
    first = {}                       # (quality, episode) -> first disc seen
    colliding = []                   # discs that overlap another at equal fidelity
    seen_ids = set()
    for disc in show_discs:
        for episode in _disc_episodes(disc):
            slot = (disc.quality, episode)
            other = first.setdefault(slot, disc)
            if other is not disc:
                for d in (other, disc):
                    if id(d) not in seen_ids:
                        seen_ids.add(id(d))
                        colliding.append(d)
    for disc in colliding:
        problems.append(Problem(
            path=os.path.join(disc.show, disc.name), kind="episode-collision",
            detail=f"shares {disc.quality.value} episode numbers with another disc in "
                   "this show; if different content, renumber one (e.g. as S00); if a "
                   "duplicate, remove one.",
        ))


def _disc_episodes(disc):
    """The (season, episode) pairs a disc covers; empty if it has no usable range
    (no span, or a malformed descending range). Such discs are 'unrangeable'."""
    return disc.span.episodes() if disc.span is not None else []


def _dedup_show(discs):
    """Keep a disc unless *every* episode it covers is also covered at *strictly
    higher* fidelity. We never drop a same-fidelity overlap: two discs of equal
    fidelity sharing episode numbers may be genuinely different content (e.g. an
    OVA and a TV series filed in one folder, both numbered S01), so dropping one
    would lose content. A real same-fidelity duplicate is therefore kept (it just
    re-rips) and is left for M6 to flag rather than silently discarded.
    """
    ranged = [d for d in discs if _disc_episodes(d)]
    unranged = [d for d in discs if not _disc_episodes(d)]  # always keep

    # Best fidelity available for each episode across the show.
    best = {}
    for disc in ranged:
        rank = _QUALITY_RANK[disc.quality]
        for episode in _disc_episodes(disc):
            best[episode] = max(best.get(episode, -1), rank)

    kept = list(unranged)
    for disc in ranged:
        rank = _QUALITY_RANK[disc.quality]
        # Keep if this disc is at the best fidelity for at least one of its episodes.
        if any(best[episode] == rank for episode in _disc_episodes(disc)):
            kept.append(disc)
    return kept


# --------------------------------------------------------------------------- #
# 3. Planning (drop already-extracted / already-served)
# --------------------------------------------------------------------------- #
def _out_subpath(disc):
    """Path under EXTRACT_DIR where a disc's rip lands."""
    if disc.media is Media.TELEVISION and disc.show:
        return os.path.join(disc.show, disc.name)  # "<Show (Q)>/<disc>"
    return disc.name


def plan(discs, extract_dir, movie_service_dirs, television_service_dirs):
    """Turn deduplicated discs into the jobs that still need ripping."""
    jobs = []
    for disc in sorted(discs, key=_out_subpath):
        subpath = _out_subpath(disc)
        out_dir = os.path.join(extract_dir, subpath)
        if os.path.isdir(out_dir):
            continue  # already extracted
        if disc.media is Media.MOVIE:
            if _movie_served(disc, movie_service_dirs):
                continue
        elif _television_served(disc, television_service_dirs):
            continue
        jobs.append(Job(source=disc.source, out_dir=out_dir, name=subpath))
    return jobs


def _movie_served(disc, movie_service_dirs):
    return any(
        os.path.isfile(os.path.join(srv, disc.name + ".mkv"))
        for srv in movie_service_dirs
    )


def _television_served(disc, service_dirs):
    """A Television disc is served iff *every* episode in its range already
    exists in the Television library. A disc with no parsable range can't be
    range-checked, so it is never considered served (it rips, and M6 flags it).
    """
    episodes = _disc_episodes(disc)
    if not episodes:  # no usable range (none, or malformed): never "served"
        return False
    return all(
        _episode_served(disc.key, season, episode, service_dirs)
        for season, episode in episodes
    )


def _episode_served(show_title, season, episode, service_dirs):
    """Glob for `<show_title> SssEee*` in the show's service folder, tolerating a
    trailing episode title and any video extension (.mkv / .m4v / ...)."""
    prefix = f"{show_title} S{season:02d}E{episode:02d}"
    for root in service_dirs:
        folder = _find_service_show(root, show_title)
        if folder is None:
            continue
        for name in os.listdir(folder):
            # require a non-digit right after the code so S01E01 != S01E010
            if name.startswith(prefix) and (
                len(name) == len(prefix) or not name[len(prefix)].isdigit()
            ):
                return True
    return False


def _find_service_show(root, show_title):
    """Locate a show's service folder by name, ignoring its quality marker."""
    if not os.path.isdir(root):
        return None
    for name in os.listdir(root):
        full = os.path.join(root, name)
        if os.path.isdir(full) and _strip_quality(name) == show_title:
            return full
    return None


# --------------------------------------------------------------------------- #
# 4. Execution
# --------------------------------------------------------------------------- #
def execute(jobs, dry_run, makemkvcon_path, problems):
    count = len(jobs)
    for index, job in enumerate(jobs, start=1):
        try:
            print(f"{index} of {count}: Extract {job.name} from {job.source}")
            makemkvcon(job.source, job.out_dir, dry_run, makemkvcon_path)
        except FileExistsError as e:
            print(f"Skipping {job.name}: temp folder {e} exists")
            problems.append(Problem(
                path=str(e), kind="stale-temp",
                detail="Left by an earlier rip; check what's in it, delete it, and re-run.",
            ))
        except (subprocess.CalledProcessError, OSError) as e:
            print(f"Error extracting {job.name}: {e}")
            problems.append(Problem(
                path=job.source, kind="extract-failed",
                detail=f"makemkvcon failed ({e}); fix the cause and re-run. "
                       "Any partial output is kept in its .temp folder.",
            ))
    if not jobs:
        print("Nothing to do!")


def report_problems(problems):
    """Print the discs that need human attention, grouped by kind."""
    if not problems:
        return
    print(f"\n{len(problems)} disc(s) need attention:")
    by_kind = {}
    for problem in problems:
        by_kind.setdefault(problem.kind, []).append(problem)
    for kind in sorted(by_kind):
        items = by_kind[kind]
        print(f"\n  [{kind}] ({len(items)})")
        for problem in items:
            print(f"    {problem.path}")
            print(f"        {problem.detail}")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Extract titles from disc backups (ISO / BDMV) with makemkvcon.",
    )
    parser.add_argument(
        "discs_dir",
        nargs="?", default=".",
        help="directory containing disc backups (default: current directory)",
    )
    parser.add_argument(
        "-n", "--dry-run",
        action="store_true",
        help="preview what would be extracted without running makemkvcon",
    )
    return parser.parse_args(argv)


def main(argv=None, config=None):
    args = parse_args(argv)
    if config is None:
        config = load_config()
    os.makedirs(config.extract_dir, exist_ok=True)
    problems = []
    discs = discover(args.discs_dir, problems)
    winners = deduplicate(discs, problems)
    jobs = plan(winners, config.extract_dir, config.movie_service_dirs, config.television_service_dirs)
    execute(jobs, dry_run=args.dry_run, makemkvcon_path=config.makemkvcon_path, problems=problems)
    report_problems(problems)
    # Exit non-zero when a queued rip didn't happen, so callers can tell.
    return 1 if any(p.kind in INCOMPLETE_KINDS for p in problems) else 0


if __name__ == "__main__":
    sys.exit(main())
