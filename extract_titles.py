#!/usr/bin/env python3

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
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
    ffprobe_path: str = "/usr/bin/ffprobe"
    tmdb_key_file: str = None    # file holding a TMDB read access token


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
    if "tmdb_key_file" in data:
        # Relative to config.yaml, not to wherever the script is run from.
        data["tmdb_key_file"] = os.path.join(os.path.dirname(os.path.abspath(path)), data["tmdb_key_file"])
    return Config(
        extract_dir=data["extract_dir"],
        movie_service_dirs=data["movie_service_dirs"] or [],
        television_service_dirs=data["television_service_dirs"] or [],
        **{k: data[k] for k in ("makemkvcon_path", "ffprobe_path", "tmdb_key_file") if k in data},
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
                   # | 'extract-failed' | 'stale-temp' | 'feature-not-named'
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
# Feature naming (movies): pick the ripped feature and name it (ADR-0023)
# --------------------------------------------------------------------------- #
SIZE_TIE = 0.02             # titles within 2% of the largest count as "the biggest"
RUNTIME_TOLERANCE = 0.15    # titles further than 15% from TMDB's runtime are dropped
TMDB_API = "https://api.themoviedb.org/3"


@dataclass(frozen=True)
class Title:
    """One ripped title (an MKV in a rip folder), as ffprobe reports it."""
    file: str
    seconds: int
    size: int                 # bytes
    chapters: int
    audio_channels: tuple     # channel count of each audio track

    def describe(self):
        h, rem = divmod(self.seconds, 3600)
        return (f"{self.file}: {h}:{rem // 60:02d}:{rem % 60:02d}, {self.size / 1e9:.1f} GB, "
                f"{self.chapters} chapters, {len(self.audio_channels)} audio tracks")


def parse_ffprobe(file, output):
    """Build a Title from `ffprobe -show_entries format=duration,size
    -show_entries stream=codec_type,channels -show_chapters -of json`."""
    data = json.loads(output)
    return Title(
        file=file,
        seconds=int(float(data["format"]["duration"])),
        size=int(data["format"]["size"]),
        chapters=len(data.get("chapters", [])),
        audio_channels=tuple(s.get("channels", 0) for s in data["streams"]
                             if s.get("codec_type") == "audio"),
    )


def probe_mkv(path, ffprobe_path):
    args = [ffprobe_path, "-v", "error",
            "-show_entries", "format=duration,size",
            "-show_entries", "stream=codec_type,channels",
            "-show_chapters", "-of", "json", path]
    result = subprocess.run(args, check=True, capture_output=True, text=True)
    return parse_ffprobe(os.path.basename(path), result.stdout)


def choose_feature(titles, expected_seconds):
    """Pick a movie's feature among its ripped titles the way it's done by hand
    (ADR-0023): of the titles close to the expected runtime, the biggest; among
    tied biggest, the one with chapters; then the most complete audio.
    Returns (feature, candidates): the feature is None when there's no clear
    choice, and candidates are the titles in contention.
    """
    titles = [t for t in titles
              if abs(t.seconds - expected_seconds) <= RUNTIME_TOLERANCE * expected_seconds]
    if not titles:
        return None, []
    largest = max(t.size for t in titles)
    biggest = [t for t in titles if t.size >= largest * (1 - SIZE_TIE)]
    chaptered = [t for t in biggest if t.chapters]
    if len(chaptered) == 1:
        return chaptered[0], biggest
    pool = chaptered or biggest

    def audio_rank(t):
        return (len(t.audio_channels), sum(t.audio_channels))

    best = max(audio_rank(t) for t in pool)
    finalists = [t for t in pool if audio_rank(t) == best]
    if len(finalists) == 1:
        return finalists[0], biggest
    return None, finalists


def _tmdb_get(path, token, **query):
    url = f"{TMDB_API}{path}?{urllib.parse.urlencode(query)}"
    request = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}", "accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def _same_title(a, b):
    """Compare titles ignoring case and punctuation ("Dr Caligari" == "Dr. Caligari")."""
    return re.sub(r"[^a-z0-9]", "", a.lower()) == re.sub(r"[^a-z0-9]", "", b.lower())


def tmdb_runtime(title, year, token):
    """The runtime in minutes TMDB lists for exactly one film with this title and
    year. Returns (minutes, None), or (None, why not)."""
    results = _tmdb_get("/search/movie", token, query=title, year=year)["results"]
    matches = [m for m in results
               if m.get("release_date", "").startswith(str(year))
               and (_same_title(m.get("title", ""), title)
                    or _same_title(m.get("original_title", ""), title))]
    if len(matches) != 1:
        found = "no film" if not matches else f"{len(matches)} films"
        return None, f'TMDB has {found} titled "{title}" from {year}'
    runtime = _tmdb_get(f"/movie/{matches[0]['id']}", token).get("runtime")
    if not runtime:
        return None, f'TMDB lists no runtime for "{title}" ({year})'
    return runtime, None


def _title_and_year(disc):
    """ "Brick (2006) (UHD)" -> ("Brick", 2006), or None if the name has no year."""
    match = re.fullmatch(r"(.+?) \((\d{4})\)", sanitize_title(_strip_quality(disc.name)))
    return (match.group(1), int(match.group(2))) if match else None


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


# --------------------------------------------------------------------------- #
# 5. Feature naming
# --------------------------------------------------------------------------- #
def name_features(discs, extract_dir, movie_service_dirs, dry_run, ffprobe_path, tmdb_token, problems):
    """Rename each ripped movie's feature to "<disc name>.mkv" in its rip folder
    (ADR-0023), leaving the other titles for the user to check and clear out.

    Covers every movie rip folder without that file yet, so earlier rips are
    named too. A disc already served is skipped: once the feature has been moved
    to the service folder, the leftovers must not be picked again. Where the
    feature isn't clear, nothing is renamed and the disc is reported.
    """
    for disc in sorted(discs, key=_out_subpath):
        if disc.media is not Media.MOVIE or _movie_served(disc, movie_service_dirs):
            continue
        out_dir = os.path.join(extract_dir, _out_subpath(disc))
        target = os.path.join(out_dir, disc.name + ".mkv")
        if not os.path.isdir(out_dir) or os.path.exists(target):
            continue
        title_year = _title_and_year(disc)
        if not tmdb_token or not title_year:
            why = "no TMDB key is configured" if not tmdb_token else "the disc name has no (year)"
            problems.append(Problem(
                path=out_dir, kind="feature-not-named",
                detail=f"Can't check runtimes because {why}; name the feature by hand.",
            ))
            continue
        try:
            runtime, why = tmdb_runtime(*title_year, tmdb_token)
            titles = [probe_mkv(os.path.join(out_dir, f), ffprobe_path)
                      for f in sorted(os.listdir(out_dir)) if f.endswith(".mkv")]
        except (subprocess.CalledProcessError, OSError, ValueError, KeyError) as e:
            problems.append(Problem(
                path=out_dir, kind="feature-not-named",
                detail=f"Couldn't look up or read the titles ({e}); name the feature by hand.",
            ))
            continue
        if runtime is None:
            problems.append(Problem(
                path=out_dir, kind="feature-not-named",
                detail=f"{why}, so the runtime can't be checked; name the feature by hand.",
            ))
            continue
        feature, candidates = choose_feature(titles, runtime * 60)
        if feature is None:
            if candidates:
                detail = ("Can't tell which title is the feature: "
                          + "; ".join(t.describe() for t in candidates)
                          + f'. Rename the right one to "{disc.name}.mkv".')
            else:
                detail = (f"No title is within {RUNTIME_TOLERANCE:.0%} of TMDB's runtime "
                          f"({runtime} min); not a feature film? Name it by hand.")
            problems.append(Problem(path=out_dir, kind="feature-not-named", detail=detail))
            continue
        print(f"Feature of {disc.name}: {feature.describe()}")
        if dry_run:
            print(f"  would rename it to {disc.name}.mkv")
            continue
        os.rename(os.path.join(out_dir, feature.file), target)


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


def _read_token(path):
    if not path:
        return None
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError as e:
        sys.exit(f"ERROR: can't read tmdb_key_file: {e}")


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
    name_features(winners, config.extract_dir, config.movie_service_dirs,
                  dry_run=args.dry_run, ffprobe_path=config.ffprobe_path,
                  tmdb_token=_read_token(config.tmdb_key_file), problems=problems)
    report_problems(problems)
    # Exit non-zero when a queued rip didn't happen, so callers can tell.
    return 1 if any(p.kind in INCOMPLETE_KINDS for p in problems) else 0


if __name__ == "__main__":
    sys.exit(main())
