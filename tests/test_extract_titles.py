"""Tests for extract_titles.py.

The script inspects the filesystem only *structurally* (os.listdir / isdir /
isfile) and classifies discs by **name**; it never reads disc contents. So these
tests reconstruct an empty skeleton filesystem from a `find -printf '%y\\t%p\\n'`
listing (see TESTING.md) and run the real functions against it -- no logic is
re-implemented here.

The big regression case is `test_golden_nothing_to_do`: a real snapshot of the
fully-extracted ("up to date") library, where the script must decide there is
nothing left to rip.
"""

import contextlib
import importlib.util
import io
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def load_et():
    """Load a *fresh* copy of the module so the module-level title dicts start
    empty for every test."""
    spec = importlib.util.spec_from_file_location(
        "extract_titles_under_test", REPO / "extract_titles.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def et():
    return load_et()


def build_skeleton(listing_text, root):
    """Materialize an empty skeleton from a `find -printf '%y\\t%p\\n'` listing.

    `d` lines become directories, anything else becomes an empty file. Empty
    dirs/files are sufficient because the script never reads contents.
    """
    root = Path(root)
    for line in listing_text.strip("\n").splitlines():
        if not line.strip():
            continue
        kind, rel = line.split("\t", 1)
        target = root / rel
        if kind == "d":
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.touch()
    return root


def build_from_fixture(name, root):
    return build_skeleton((FIXTURES / name).read_text(), root)


def run_discovery(et, discs_root, monkeypatch):
    """Run the real discovery phase against a reconstructed library and return
    copies of the (uhd, hd, sd) title dicts."""
    monkeypatch.chdir(discs_root)
    et.BACKUP_DIR = "."
    et.uhd_titles.clear()
    et.hd_titles.clear()
    et.sd_titles.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        et.discover_dir(".")
    return dict(et.uhd_titles), dict(et.hd_titles), dict(et.sd_titles)


def run_main(et, discs_root, service_dirs, extract_dir, monkeypatch):
    """Run the real main() (dry-run) and return its stdout."""
    monkeypatch.chdir(discs_root)
    et.do_it = False  # never actually rip
    et.BACKUP_DIR = "."
    et.EXTRACT_DIR = str(extract_dir)
    et.SERVICE_DIRS = [str(s) for s in service_dirs]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        et.main()
    return buf.getvalue()


def extract_lines(output):
    """The 'N of M: Extract <movie> from <path>' lines main() prints per rip."""
    return [l for l in output.splitlines() if ": Extract " in l]


# --------------------------------------------------------------------------- #
# Golden regression: the fully-extracted library has nothing to do
# --------------------------------------------------------------------------- #
def test_golden_nothing_to_do(et, tmp_path, monkeypatch):
    """Snapshot of the real 'up to date' library: every deduped winner is
    already served, so the script must rip nothing.

    This is the high-value regression: it exercises classification, the skip
    markers, UHD>HD>SD dedup, and the already-serving skip across both service
    dirs all at once.
    """
    discs = build_from_fixture("Discs-Movies.txt", tmp_path / "discs")
    srv_movies = build_from_fixture("Service-Movies.txt", tmp_path / "srv-movies")
    srv_anime = build_from_fixture("Service-Movies-Anime.txt", tmp_path / "srv-anime")
    extract = tmp_path / "extract"

    out = run_main(et, discs, [srv_movies, srv_anime], extract, monkeypatch)

    assert "Nothing to do!" in out
    assert extract_lines(out) == []


def test_golden_discovery_counts(et, tmp_path, monkeypatch):
    """Pin the discovered/deduped counts for the snapshot library so an
    accidental change in classification is caught explicitly."""
    discs = build_from_fixture("Discs-Movies.txt", tmp_path / "discs")
    uhd, hd, sd = run_discovery(et, discs, monkeypatch)

    assert (len(uhd), len(hd), len(sd)) == (149, 255, 145)

    winners = {}
    for d in (uhd, hd, sd):
        for key, path in d.items():
            winners.setdefault(key, path)
    assert len(winners) == 403


# --------------------------------------------------------------------------- #
# Classification
# --------------------------------------------------------------------------- #
def test_classification_by_format(et, tmp_path, monkeypatch):
    listing = """\
d\t.
d\t./Movie A (1990) (UHD)
d\t./Movie A (1990) (UHD)/BDMV
d\t./Movie B (1991) (HD)
d\t./Movie B (1991) (HD)/BDMV
f\t./Movie C (1992) (SD).iso
"""
    discs = build_skeleton(listing, tmp_path / "discs")
    uhd, hd, sd = run_discovery(et, discs, monkeypatch)

    assert list(uhd) == ["./Movie A (1990)"]
    assert list(hd) == ["./Movie B (1991)"]
    assert list(sd) == ["./Movie C (1992)"]


def test_unpacked_dvd_with_video_ts_is_not_a_bluray(et, tmp_path, monkeypatch):
    """A folder with VIDEO_TS but no BDMV and no .iso is not classified as a
    disc by discovery (it is only handled later, in main, for an .iso entry)."""
    listing = """\
d\t.
d\t./Plain Folder (HD)
d\t./Plain Folder (HD)/VIDEO_TS
"""
    discs = build_skeleton(listing, tmp_path / "discs")
    uhd, hd, sd = run_discovery(et, discs, monkeypatch)
    assert (uhd, hd, sd) == ({}, {}, {})


# --------------------------------------------------------------------------- #
# Skip markers
# --------------------------------------------------------------------------- #
SKIP_FOLDERS = [
    "Movie (HD) (Broken)",
    "Movie (HD) (Bonus Disc)",
    "Movie (HD) (Fullscreen)",
    "Movie (HD) (Interactive)",
    "Movie (HD) (Side A)",
    "Movie (HD) (Side B)",
    "Movie (3D) (HD)",
    "Movie (Director's Cut) (HD)",  # matches " Cut)"
    "Movie (Special Edition) (HD)",  # matches " Edition)"
    "Movie (Theatrical Version) (HD)",  # matches " Version)"
]


@pytest.mark.parametrize("name", SKIP_FOLDERS)
def test_skip_markers_bluray(et, tmp_path, monkeypatch, name):
    listing = f"d\t.\nd\t./{name}\nd\t./{name}/BDMV\n"
    discs = build_skeleton(listing, tmp_path / "discs")
    uhd, hd, sd = run_discovery(et, discs, monkeypatch)
    assert (uhd, hd, sd) == ({}, {}, {}), f"{name!r} should be skipped"


def test_skip_marker_on_iso(et, tmp_path, monkeypatch):
    listing = "d\t.\nf\t./Movie (SD) (Bonus Disc).iso\n"
    discs = build_skeleton(listing, tmp_path / "discs")
    uhd, hd, sd = run_discovery(et, discs, monkeypatch)
    assert sd == {}


# --------------------------------------------------------------------------- #
# Deduplication priority (UHD > HD > SD)
# --------------------------------------------------------------------------- #
def test_dedup_prefers_uhd(et, tmp_path, monkeypatch):
    """Same title in all three formats -> only the UHD copy is queued."""
    listing = """\
d\t.
d\t./Test Movie (2000) (UHD)
d\t./Test Movie (2000) (UHD)/BDMV
d\t./Test Movie (2000) (HD)
d\t./Test Movie (2000) (HD)/BDMV
f\t./Test Movie (2000) (SD).iso
"""
    discs = build_skeleton(listing, tmp_path / "discs")
    out = run_main(et, discs, [], tmp_path / "extract", monkeypatch)

    lines = extract_lines(out)
    assert len(lines) == 1
    assert "Test Movie (2000) (UHD)" in lines[0]
    assert "(HD)" not in lines[0] and "(SD)" not in lines[0]


def test_dedup_prefers_hd_over_sd(et, tmp_path, monkeypatch):
    listing = """\
d\t.
d\t./Test Movie (2000) (HD)
d\t./Test Movie (2000) (HD)/BDMV
f\t./Test Movie (2000) (SD).iso
"""
    discs = build_skeleton(listing, tmp_path / "discs")
    out = run_main(et, discs, [], tmp_path / "extract", monkeypatch)

    lines = extract_lines(out)
    assert len(lines) == 1
    assert "Test Movie (2000) (HD)" in lines[0]


# --------------------------------------------------------------------------- #
# Title-key normalization
# --------------------------------------------------------------------------- #
def test_criterion_collection_normalizes_to_same_key(et, tmp_path, monkeypatch):
    """A Criterion UHD and a plain HD of the same film share a key and dedup to
    the UHD copy -- proving '(Criterion Collection)' is stripped from the key."""
    listing = """\
d\t.
d\t./Some Film (1980) (Criterion Collection) (UHD)
d\t./Some Film (1980) (Criterion Collection) (UHD)/BDMV
d\t./Some Film (1980) (HD)
d\t./Some Film (1980) (HD)/BDMV
"""
    discs = build_skeleton(listing, tmp_path / "discs")
    uhd, hd, sd = run_discovery(et, discs, monkeypatch)
    assert list(uhd) == ["./Some Film (1980)"]
    assert list(hd) == ["./Some Film (1980)"]

    out = run_main(et, discs, [], tmp_path / "extract", monkeypatch)
    assert len(extract_lines(out)) == 1  # deduped to a single title


# --------------------------------------------------------------------------- #
# Already-serving skip
# --------------------------------------------------------------------------- #
def test_skips_already_served_title(et, tmp_path, monkeypatch):
    listing = """\
d\t.
d\t./Served Movie (2000) (UHD)
d\t./Served Movie (2000) (UHD)/BDMV
"""
    discs = build_skeleton(listing, tmp_path / "discs")
    srv = build_skeleton(
        "d\t.\nf\t./Served Movie (2000) (UHD).mkv\n", tmp_path / "srv"
    )
    out = run_main(et, discs, [srv], tmp_path / "extract", monkeypatch)
    assert "Nothing to do!" in out
    assert extract_lines(out) == []


def test_skips_already_extracted_title(et, tmp_path, monkeypatch):
    listing = """\
d\t.
d\t./Pending Movie (2000) (UHD)
d\t./Pending Movie (2000) (UHD)/BDMV
"""
    discs = build_skeleton(listing, tmp_path / "discs")
    extract = tmp_path / "extract"
    extract.mkdir()
    (extract / "Pending Movie (2000) (UHD)").mkdir()  # already extracted
    out = run_main(et, discs, [], extract, monkeypatch)
    assert "Nothing to do!" in out
    assert extract_lines(out) == []


# NOTE: behavior that doesn't exist yet (warn on an unmarked BDMV folder,
# synthesize (SD) for an unmarked .iso) is tracked in TODO.md. Tests for those
# will be added alongside their implementation, not before.
