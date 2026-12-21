"""Tests for extract_titles.py.

The script inspects the filesystem only *structurally* (os.listdir / isdir /
isfile) and classifies discs by **name**; it never reads disc contents. So these
tests reconstruct an empty skeleton filesystem from a `find -printf '%y\\t%p\\n'`
listing (see docs/testing.md) and run the real phases against it -- no logic is
re-implemented here.

The big regression case is `test_golden_nothing_to_do`: a real snapshot of the
fully-extracted ("up to date") library, where the script must decide there is
nothing left to rip.
"""

import contextlib
import importlib.util
import io
import os
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def load_et():
    """Load a fresh copy of the module for each test."""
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


def discover(et, discs_root, monkeypatch):
    """Run the real discovery phase against a reconstructed library."""
    return et.discover(str(discs_root))


def keys(et, discs, quality):
    """Sorted, de-duplicated dedup-keys at a given quality."""
    return sorted({d.key for d in discs if d.quality is quality})


def run_main(et, discs_root, service_dirs, extract_dir, monkeypatch, tv_service_dirs=()):
    """Run the real main() via the --dry-run CLI and return its stdout."""
    config = et.Config(
        extract_dir=str(extract_dir),
        movie_service_dirs=[str(s) for s in service_dirs],
        television_service_dirs=[str(s) for s in tv_service_dirs],
    )
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        et.main(["--dry-run", str(discs_root)], config=config)
    return buf.getvalue()


def extract_lines(output):
    """The 'N of M: Extract <movie> from <path>' lines emitted per rip."""
    return [l for l in output.splitlines() if ": Extract " in l]


# --------------------------------------------------------------------------- #
# Golden regression: the fully-extracted library has nothing to do
# --------------------------------------------------------------------------- #
def test_golden_nothing_to_do(et, tmp_path, monkeypatch):
    """Snapshot of the real 'up to date' library: every deduped winner is
    already served, so the script must rip nothing.

    Exercises classification, the skip markers, UHD>HD>SD dedup, and the
    already-serving skip across both service dirs all at once.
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
    discs = discover(et, build_from_fixture("Discs-Movies.txt", tmp_path / "discs"), monkeypatch)

    assert len(keys(et, discs, et.Quality.UHD)) == 149
    assert len(keys(et, discs, et.Quality.HD)) == 255
    assert len(keys(et, discs, et.Quality.SD)) == 145
    assert len(et.deduplicate(discs)) == 403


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
    discs = discover(et, build_skeleton(listing, tmp_path / "discs"), monkeypatch)

    assert [os.path.basename(k) for k in keys(et, discs, et.Quality.UHD)] == ["Movie A (1990)"]
    assert [os.path.basename(k) for k in keys(et, discs, et.Quality.HD)] == ["Movie B (1991)"]
    assert [os.path.basename(k) for k in keys(et, discs, et.Quality.SD)] == ["Movie C (1992)"]


def test_unpacked_dvd_with_video_ts_is_not_a_bluray(et, tmp_path, monkeypatch):
    """A folder with VIDEO_TS but no BDMV and no .iso is not classified as a
    disc by discovery (it is only handled when its name ends in .iso)."""
    listing = """\
d\t.
d\t./Plain Folder (HD)
d\t./Plain Folder (HD)/VIDEO_TS
"""
    discs = discover(et, build_skeleton(listing, tmp_path / "discs"), monkeypatch)
    assert discs == []


# --------------------------------------------------------------------------- #
# Skip markers
# --------------------------------------------------------------------------- #
SKIP_FOLDERS = [
    "Movie (HD) (Broken)",
    "Movie (HD) (Bonus Disc)",
    "Movie (HD) (Bonus Disc 2 - The Unseen)",  # numbered/elaborated variant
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
    discs = discover(et, build_skeleton(listing, tmp_path / "discs"), monkeypatch)
    assert discs == [], f"{name!r} should be skipped"


def test_skip_marker_on_iso(et, tmp_path, monkeypatch):
    listing = "d\t.\nf\t./Movie (SD) (Bonus Disc).iso\n"
    discs = discover(et, build_skeleton(listing, tmp_path / "discs"), monkeypatch)
    assert discs == []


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
    root = build_skeleton(listing, tmp_path / "discs")
    discs = discover(et, root, monkeypatch)
    uhd_keys = keys(et, discs, et.Quality.UHD)
    hd_keys = keys(et, discs, et.Quality.HD)
    assert len(uhd_keys) == 1 and uhd_keys == hd_keys  # Criterion suffix stripped; both share a key

    out = run_main(et, root, [], tmp_path / "extract", monkeypatch)
    assert len(extract_lines(out)) == 1  # deduped to a single title


# --------------------------------------------------------------------------- #
# Already-serving / already-extracted skip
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


# --------------------------------------------------------------------------- #
# Bonus-disc skip widening (M1): numbered variants are skipped, and a numbered
# bonus disc no longer collides with its feature's dedup key.
# --------------------------------------------------------------------------- #
def test_numbered_bonus_disc_does_not_collide_with_feature(et, tmp_path, monkeypatch):
    listing = """\
d\t.
d\t./Citizen Kane (1941) (HD)
d\t./Citizen Kane (1941) (HD)/BDMV
d\t./Citizen Kane (1941) (HD) (Bonus Disc 1)
d\t./Citizen Kane (1941) (HD) (Bonus Disc 1)/BDMV
"""
    discs = discover(et, build_skeleton(listing, tmp_path / "discs"), monkeypatch)
    # Only the feature is discovered; the numbered bonus disc is skipped.
    assert [d.name for d in discs] == ["Citizen Kane (1941) (HD)"]


# --------------------------------------------------------------------------- #
# Extraction seam: the makemkvcon invocation (--dry-run vs real) and argv.
# --------------------------------------------------------------------------- #
def _stub_runner(et, monkeypatch):
    """Record makemkvcon argv; stub out the real side effects."""
    recorded = []
    monkeypatch.setattr(et.subprocess, "run", lambda args, **k: recorded.append(args))
    monkeypatch.setattr(et.time, "sleep", lambda *_: None)
    monkeypatch.setattr(et.os, "makedirs", lambda *a, **k: None)
    monkeypatch.setattr(et.os, "rename", lambda *a, **k: None)
    return recorded


def test_makemkvcon_iso_source_argv(et, tmp_path, monkeypatch):
    recorded = _stub_runner(et, monkeypatch)
    out = str(tmp_path / "Movie (SD)")
    et.makemkvcon("./Movie (SD).iso", out, dry_run=False, makemkvcon_path="mkv-tool")
    assert recorded == [["mkv-tool", "mkv", "iso:./Movie (SD).iso", "all", out + ".temp"]]


def test_makemkvcon_bdmv_file_source_argv(et, tmp_path, monkeypatch):
    recorded = _stub_runner(et, monkeypatch)
    out = str(tmp_path / "Movie (HD)")
    et.makemkvcon("./Movie (HD)/BDMV", out, dry_run=False, makemkvcon_path="mkv-tool")
    assert recorded == [["mkv-tool", "mkv", "file:./Movie (HD)/BDMV", "all", out + ".temp"]]


def test_makemkvcon_dry_run_does_not_invoke_subprocess(et, tmp_path, monkeypatch):
    recorded = _stub_runner(et, monkeypatch)
    et.makemkvcon("./Movie (SD).iso", str(tmp_path / "out"), dry_run=True, makemkvcon_path="mkv-tool")
    assert recorded == []


def test_default_invocation_executes(et, tmp_path, monkeypatch):
    """No --dry-run => the script actually invokes makemkvcon (polarity check)."""
    listing = "d\t.\nd\t./Movie (2000) (UHD)\nd\t./Movie (2000) (UHD)/BDMV\n"
    discs_dir = build_skeleton(listing, tmp_path / "discs")
    config = et.Config(
        extract_dir=str(tmp_path / "extract"),
        movie_service_dirs=[],
        television_service_dirs=[],
    )
    recorded = _stub_runner(et, monkeypatch)
    with contextlib.redirect_stdout(io.StringIO()):
        et.main([str(discs_dir)], config=config)  # default: execute
    expected_source = str(discs_dir / "Movie (2000) (UHD)" / "BDMV")
    expected_out = str(tmp_path / "extract" / "Movie (2000) (UHD)") + ".temp"
    assert recorded == [[config.makemkvcon_path, "mkv", f"file:{expected_source}", "all", expected_out]]


def _run_one_movie(et, tmp_path, monkeypatch, run, argv=()):
    """Run main() over a single UHD movie disc with `run` standing in for
    subprocess.run. Returns (exit status, stdout, the rip's .temp path)."""
    listing = "d\t.\nd\t./Movie (2000) (UHD)\nd\t./Movie (2000) (UHD)/BDMV\n"
    discs_dir = build_skeleton(listing, tmp_path / "discs")
    config = et.Config(
        extract_dir=str(tmp_path / "extract"),
        movie_service_dirs=[],
        television_service_dirs=[],
    )
    monkeypatch.setattr(et.subprocess, "run", run)
    monkeypatch.setattr(et.time, "sleep", lambda *_: None)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        status = et.main([*argv, str(discs_dir)], config=config)
    return status, out.getvalue(), tmp_path / "extract" / "Movie (2000) (UHD).temp"


def test_failed_rip_is_reported_and_removes_empty_temp(et, tmp_path, monkeypatch):
    def run(args, **kwargs):
        raise et.subprocess.CalledProcessError(127, args)
    status, out, temp = _run_one_movie(et, tmp_path, monkeypatch, run)
    assert status == 1
    assert "[extract-failed] (1)" in out
    assert not temp.exists()  # empty, so a re-run isn't blocked


def test_failed_rip_keeps_partial_output(et, tmp_path, monkeypatch):
    def run(args, **kwargs):
        Path(args[-1], "title_t00.mkv").write_bytes(b"partial")
        raise et.subprocess.CalledProcessError(1, args)
    status, out, temp = _run_one_movie(et, tmp_path, monkeypatch, run)
    assert status == 1
    assert "[extract-failed] (1)" in out
    assert (temp / "title_t00.mkv").read_bytes() == b"partial"  # never deleted


def test_missing_makemkvcon_is_reported(et, tmp_path, monkeypatch):
    def run(args, **kwargs):
        raise FileNotFoundError(args[0])
    status, out, temp = _run_one_movie(et, tmp_path, monkeypatch, run)
    assert status == 1
    assert "[extract-failed] (1)" in out
    assert not temp.exists()


@pytest.mark.parametrize("argv", [(), ("--dry-run",)])
def test_stale_temp_is_reported_not_ripped(et, tmp_path, monkeypatch, argv):
    (tmp_path / "extract" / "Movie (2000) (UHD).temp").mkdir(parents=True)
    calls = []
    status, out, temp = _run_one_movie(et, tmp_path, monkeypatch, lambda args, **k: calls.append(args), argv)
    assert calls == []
    assert status == 1
    assert "[stale-temp] (1)" in out
    assert temp.is_dir()  # left for the user to inspect


def test_successful_run_exits_zero(et, tmp_path, monkeypatch):
    status, out, temp = _run_one_movie(et, tmp_path, monkeypatch, lambda args, **k: None)
    assert status == 0
    assert (tmp_path / "extract" / "Movie (2000) (UHD)").is_dir()
    assert not temp.exists()


# --------------------------------------------------------------------------- #
# Television discovery (M3): show-vs-movie, fidelity resolution, span parsing
# --------------------------------------------------------------------------- #
def television(discs, et):
    return [d for d in discs if d.media is et.Media.TELEVISION]


def test_television_discovery_invariants(et, tmp_path, monkeypatch):
    """Invariants over the real Television fixture (robust to ongoing cleanup --
    exact counts belong to the synthetic tests and the frozen movies golden)."""
    discs = discover(et, build_from_fixture("Discs-Television.txt", tmp_path / "discs"), monkeypatch)
    tv = television(discs, et)
    assert tv, "the Television fixture should discover some discs"
    # Every Television disc resolves to a quality and belongs to a show.
    assert all(d.quality is not None and d.show for d in tv)
    # The Television tree contains no movies (and none are misclassified).
    assert [d for d in discs if d.media is et.Media.MOVIE] == []


def test_movies_fixture_has_no_television(et, tmp_path, monkeypatch):
    discs = discover(et, build_from_fixture("Discs-Movies.txt", tmp_path / "discs"), monkeypatch)
    assert television(discs, et) == []


def test_television_bdmv_show(et, tmp_path, monkeypatch):
    listing = """\
d\t.
d\t./Chernobyl (UHD)
d\t./Chernobyl (UHD)/Chernobyl S01E01-E03
d\t./Chernobyl (UHD)/Chernobyl S01E01-E03/BDMV
d\t./Chernobyl (UHD)/Chernobyl S01E04-E05
d\t./Chernobyl (UHD)/Chernobyl S01E04-E05/BDMV
"""
    tv = television(discover(et, build_skeleton(listing, tmp_path / "d"), monkeypatch), et)
    assert {d.name for d in tv} == {"Chernobyl S01E01-E03", "Chernobyl S01E04-E05"}
    assert {d.key for d in tv} == {"Chernobyl"}                  # one show key
    assert all(d.quality is et.Quality.UHD for d in tv)         # from folder
    assert all(d.show == "Chernobyl (UHD)" for d in tv)
    first = next(d for d in tv if d.name.endswith("E01-E03"))
    assert (first.span.season, first.span.start, first.span.end) == (1, 1, 3)
    assert first.source.endswith("Chernobyl S01E01-E03/BDMV")


def test_television_iso_show(et, tmp_path, monkeypatch):
    listing = "d\t.\nd\t./24 (SD)\nf\t./24 (SD)/24 (2001) S01E01-E04.iso\n"
    tv = television(discover(et, build_skeleton(listing, tmp_path / "d"), monkeypatch), et)
    assert len(tv) == 1
    disc = tv[0]
    assert disc.quality is et.Quality.SD
    assert disc.key == "24"
    assert disc.name == "24 (2001) S01E01-E04"
    assert (disc.span.season, disc.span.start, disc.span.end) == (1, 1, 4)
    assert disc.source.endswith("24 (2001) S01E01-E04.iso")


def test_television_fidelity_override(et, tmp_path, monkeypatch):
    """A disc carrying its own marker overrides the show-folder default."""
    listing = """\
d\t.
d\t./Twin Peaks (HD)
d\t./Twin Peaks (HD)/Twin Peaks S01E01-E03
d\t./Twin Peaks (HD)/Twin Peaks S01E01-E03/BDMV
d\t./Twin Peaks (HD)/Twin Peaks S00E01 (UHD)
d\t./Twin Peaks (HD)/Twin Peaks S00E01 (UHD)/BDMV
"""
    tv = television(discover(et, build_skeleton(listing, tmp_path / "d"), monkeypatch), et)
    by_q = {d.name: d.quality for d in tv}
    assert by_q["Twin Peaks S01E01-E03"] is et.Quality.HD          # inherits folder
    assert by_q["Twin Peaks S00E01 (UHD)"] is et.Quality.UHD       # override
    assert {d.key for d in tv} == {"Twin Peaks"}


@pytest.mark.parametrize("disc_name,expected", [
    ("Show S02E04-E07", (2, 4, 7)),
    ("Show S00E03", (0, 3, 3)),          # single special
    ("Show S1E1", (1, 1, 1)),            # un-padded still parses
    ("Show Disc One", None),             # no range -> None (M6 problem)
    ("MAD_MEN_S1_D1", None),             # volume label -> None
])
def test_television_span_parsing(et, tmp_path, monkeypatch, disc_name, expected):
    listing = f"d\t.\nd\t./Show (HD)\nd\t./Show (HD)/{disc_name}\nd\t./Show (HD)/{disc_name}/BDMV\n"
    tv = television(discover(et, build_skeleton(listing, tmp_path / "d"), monkeypatch), et)
    assert len(tv) == 1
    span = tv[0].span
    got = None if span is None else (span.season, span.start, span.end)
    assert got == expected


# --------------------------------------------------------------------------- #
# Television dedup (M4): per-episode best fidelity, union coverage
# --------------------------------------------------------------------------- #
def tv_deduped(et, discs):
    return [d for d in et.deduplicate(discs) if d.media is et.Media.TELEVISION]


def test_television_dedup_invariants(et, tmp_path, monkeypatch):
    """Over the real fixture: dedup drops a disc *only* if every episode it covers
    is also covered at strictly higher fidelity, and never loses episode coverage.
    These hold regardless of how the library is reorganized."""
    discs = discover(et, build_from_fixture("Discs-Television.txt", tmp_path / "discs"), monkeypatch)
    tv = television(discs, et)
    deduped = tv_deduped(et, discs)
    rank = et._QUALITY_RANK

    # Best kept fidelity for each (show, episode).
    kept_best = {}
    for d in deduped:
        for ep in et._disc_episodes(d):
            kept_best[(d.key, ep)] = max(kept_best.get((d.key, ep), -1), rank[d.quality])

    kept_ids = {id(d) for d in deduped}
    for d in tv:
        if id(d) in kept_ids:
            continue
        episodes = et._disc_episodes(d)
        assert episodes, "unrangeable discs must never be dropped"
        for ep in episodes:
            assert kept_best.get((d.key, ep), -1) > rank[d.quality], (
                f"dropped {d.name!r} but episode {ep} isn't covered at higher fidelity")

    # Union coverage is preserved: every (show, episode) seen still covered.
    seen = {(d.key, ep) for d in tv for ep in et._disc_episodes(d)}
    kept = {(d.key, ep) for d in deduped for ep in et._disc_episodes(d)}
    assert seen == kept


def test_dedup_drops_lower_fidelity_show(et, tmp_path, monkeypatch):
    """Same show in HD and SD: the SD discs are dropped."""
    listing = """\
d\t.
d\t./Show (HD)
d\t./Show (HD)/Show S01E01-E03
d\t./Show (HD)/Show S01E01-E03/BDMV
d\t./Show (SD)
f\t./Show (SD)/Show S01E01-E03.iso
"""
    deduped = tv_deduped(et, discover(et, build_skeleton(listing, tmp_path / "d"), monkeypatch))
    assert {d.quality for d in deduped} == {et.Quality.HD}
    assert len(deduped) == 1


def test_dedup_partial_uhd_overlay_keeps_both(et, tmp_path, monkeypatch):
    """A UHD override for some episodes + an HD disc for the whole season: both
    kept (UHD wins its episodes, HD covers the rest); an SD copy is dropped."""
    listing = """\
d\t.
d\t./Show (HD)
d\t./Show (HD)/Show S01E01-E10
d\t./Show (HD)/Show S01E01-E10/BDMV
d\t./Show (HD)/Show S01E01-E03 (UHD)
d\t./Show (HD)/Show S01E01-E03 (UHD)/BDMV
d\t./Show (SD)
f\t./Show (SD)/Show S01E01-E10.iso
"""
    deduped = tv_deduped(et, discover(et, build_skeleton(listing, tmp_path / "d"), monkeypatch))
    kept = {d.name: d.quality for d in deduped}
    assert kept == {
        "Show S01E01-E10": et.Quality.HD,        # best for E04-E10
        "Show S01E01-E03 (UHD)": et.Quality.UHD,  # best for E01-E03
    }  # the SD disc is dropped


def test_dedup_keeps_same_fidelity_overlap(et, tmp_path, monkeypatch):
    """Two same-fidelity discs sharing episode numbers (e.g. an OVA and a series
    in one folder) are BOTH kept -- dropping one could lose distinct content."""
    listing = """\
d\t.
d\t./Read or Die (HD)
d\t./Read or Die (HD)/OVA S01E01-E03
d\t./Read or Die (HD)/OVA S01E01-E03/BDMV
d\t./Read or Die (HD)/The TV S01E01-E03
d\t./Read or Die (HD)/The TV S01E01-E03/BDMV
"""
    deduped = tv_deduped(et, discover(et, build_skeleton(listing, tmp_path / "d"), monkeypatch))
    assert {d.name for d in deduped} == {"OVA S01E01-E03", "The TV S01E01-E03"}


def test_dedup_keeps_unranged_discs(et, tmp_path, monkeypatch):
    """A disc with no parsable span can't be reasoned about -> always kept."""
    listing = """\
d\t.
d\t./Show (HD)
d\t./Show (HD)/Show S01E01-E03
d\t./Show (HD)/Show S01E01-E03/BDMV
d\t./Show (HD)/Show Bonus Reel
d\t./Show (HD)/Show Bonus Reel/BDMV
"""
    deduped = tv_deduped(et, discover(et, build_skeleton(listing, tmp_path / "d"), monkeypatch))
    assert {d.name for d in deduped} == {"Show S01E01-E03", "Show Bonus Reel"}


# --------------------------------------------------------------------------- #
# Television serving-skip + temp layout (M5)
# --------------------------------------------------------------------------- #
_SHOW = "d\t.\nd\t./Chernobyl (UHD)\nd\t./Chernobyl (UHD)/Chernobyl S01E01-E03\nd\t./Chernobyl (UHD)/Chernobyl S01E01-E03/BDMV\n"


def test_television_skipped_when_all_episodes_served(et, tmp_path, monkeypatch):
    discs = build_skeleton(_SHOW, tmp_path / "discs")
    # service folder name *without* the quality marker; titled + .m4v episodes
    srv = build_skeleton(
        "d\t.\nd\t./Chernobyl\n"
        "f\t./Chernobyl/Chernobyl S01E01 - 1-23-87.mkv\n"
        "f\t./Chernobyl/Chernobyl S01E02.m4v\n"
        "f\t./Chernobyl/Chernobyl S01E03 - Open Wide O Earth.mkv\n",
        tmp_path / "tv-srv",
    )
    out = run_main(et, discs, [], tmp_path / "extract", monkeypatch, tv_service_dirs=[srv])
    assert "Nothing to do!" in out
    assert extract_lines(out) == []


def test_television_ripped_when_an_episode_missing(et, tmp_path, monkeypatch):
    discs = build_skeleton(_SHOW, tmp_path / "discs")
    srv = build_skeleton(
        "d\t.\nd\t./Chernobyl (UHD)\n"
        "f\t./Chernobyl (UHD)/Chernobyl S01E01.mkv\n"
        "f\t./Chernobyl (UHD)/Chernobyl S01E02.mkv\n",  # E03 missing
        tmp_path / "tv-srv",
    )
    out = run_main(et, discs, [], tmp_path / "extract", monkeypatch, tv_service_dirs=[srv])
    lines = extract_lines(out)
    assert len(lines) == 1
    assert "Chernobyl (UHD)/Chernobyl S01E01-E03" in lines[0]  # nested output layout


def test_television_episode_boundary_not_prefix_matched(et, tmp_path, monkeypatch):
    """S01E01 must not be satisfied by an S01E010+ file."""
    discs = build_skeleton(_SHOW, tmp_path / "discs")
    srv = build_skeleton(
        "d\t.\nd\t./Chernobyl\n"
        "f\t./Chernobyl/Chernobyl S01E010.mkv\n"
        "f\t./Chernobyl/Chernobyl S01E02.mkv\n"
        "f\t./Chernobyl/Chernobyl S01E03.mkv\n",  # E01 only matchable by S01E010 (a decoy)
        tmp_path / "tv-srv",
    )
    out = run_main(et, discs, [], tmp_path / "extract", monkeypatch, tv_service_dirs=[srv])
    assert extract_lines(out) != []  # E01 is NOT served -> must rip


def test_television_real_fixture_serving(et, tmp_path, monkeypatch):
    """End-to-end: 'Parks and Recreation' overlaps both the disc library and the
    Television service. Asserts the service has a real skipping *effect* on the
    overlapping show (robust to exactly how many episodes the service holds)."""
    discs = build_from_fixture("Discs-Television.txt", tmp_path / "discs")
    tv_srv = build_from_fixture("Service-Television.txt", tmp_path / "tv-srv")

    def parks(lines):
        return sum("Parks and Recreation" in l for l in lines)

    with_srv = extract_lines(
        run_main(et, discs, [], tmp_path / "x1", monkeypatch, tv_service_dirs=[tv_srv]))
    without_srv = extract_lines(
        run_main(et, discs, [], tmp_path / "x2", monkeypatch, tv_service_dirs=[]))

    assert len(with_srv) < len(without_srv)              # the service skips discs...
    assert parks(without_srv) - parks(with_srv) >= 10    # ...mostly the Parks discs


def test_television_malformed_range_is_not_served(et, tmp_path, monkeypatch):
    """A descending range S05-E03 yields no episodes; must not count as served."""
    listing = "d\t.\nd\t./Show (HD)\nd\t./Show (HD)/Show S01E05-E03\nd\t./Show (HD)/Show S01E05-E03/BDMV\n"
    discs = build_skeleton(listing, tmp_path / "discs")
    srv = build_skeleton("d\t.\nd\t./Show\n", tmp_path / "tv-srv")
    out = run_main(et, discs, [], tmp_path / "extract", monkeypatch, tv_service_dirs=[srv])
    assert extract_lines(out) != []  # rips rather than being falsely "served"


def test_television_unranged_disc_is_never_served(et, tmp_path, monkeypatch):
    """A disc with no parsable range can't be range-checked -> always rips."""
    listing = "d\t.\nd\t./Show (HD)\nd\t./Show (HD)/Show Disc One\nd\t./Show (HD)/Show Disc One/BDMV\n"
    discs = build_skeleton(listing, tmp_path / "discs")
    srv = build_skeleton("d\t.\nd\t./Show\nf\t./Show/Show S01E01.mkv\n", tmp_path / "tv-srv")
    out = run_main(et, discs, [], tmp_path / "extract", monkeypatch, tv_service_dirs=[srv])
    assert extract_lines(out) != []


# --------------------------------------------------------------------------- #
# Diagnostics / problems report (M6)
# --------------------------------------------------------------------------- #
def problems_for(et, root, monkeypatch):
    problems = []
    discs = et.discover(str(root), problems)
    et.deduplicate(discs, problems)
    return discs, problems


def kinds(problems):
    return sorted(p.kind for p in problems)


def test_clean_movies_library_has_no_problems(et, tmp_path, monkeypatch):
    _, problems = problems_for(et, build_from_fixture("Discs-Movies.txt", tmp_path / "d"), monkeypatch)
    assert problems == []


def test_unmarked_bdmv_is_reported_not_dropped(et, tmp_path, monkeypatch):
    listing = """\
d\t.
d\t./Network (1976) (Criterion Collection)
d\t./Network (1976) (Criterion Collection)/BDMV
"""
    discs, problems = problems_for(et, build_skeleton(listing, tmp_path / "d"), monkeypatch)
    assert discs == []                                   # not classified...
    assert [p.kind for p in problems] == ["unresolved-fidelity"]  # ...but reported
    assert "Network" in problems[0].path


def test_unparsable_span_is_reported(et, tmp_path, monkeypatch):
    listing = "d\t.\nd\t./Show (HD)\nd\t./Show (HD)/Show Disc One\nd\t./Show (HD)/Show Disc One/BDMV\n"
    discs, problems = problems_for(et, build_skeleton(listing, tmp_path / "d"), monkeypatch)
    assert len(discs) == 1 and discs[0].span is None     # still discovered
    assert [p.kind for p in problems] == ["unparsable-span"]


def test_redundant_marker_is_reported(et, tmp_path, monkeypatch):
    listing = "d\t.\nd\t./Show (HD)\nd\t./Show (HD)/Show S01E01-E03 (HD)\nd\t./Show (HD)/Show S01E01-E03 (HD)/BDMV\n"
    _, problems = problems_for(et, build_skeleton(listing, tmp_path / "d"), monkeypatch)
    assert kinds(problems) == ["redundant-marker"]


def test_override_marker_is_not_redundant(et, tmp_path, monkeypatch):
    """A disc marker that differs from the folder default is a valid override."""
    listing = "d\t.\nd\t./Show (HD)\nd\t./Show (HD)/Show S00E01 (UHD)\nd\t./Show (HD)/Show S00E01 (UHD)/BDMV\n"
    _, problems = problems_for(et, build_skeleton(listing, tmp_path / "d"), monkeypatch)
    assert "redundant-marker" not in kinds(problems)


def test_episode_collision_is_reported(et, tmp_path, monkeypatch):
    listing = """\
d\t.
d\t./Show (HD)
d\t./Show (HD)/OVA S01E01-E03
d\t./Show (HD)/OVA S01E01-E03/BDMV
d\t./Show (HD)/Series S01E01-E03
d\t./Show (HD)/Series S01E01-E03/BDMV
"""
    _, problems = problems_for(et, build_skeleton(listing, tmp_path / "d"), monkeypatch)
    collisions = [p for p in problems if p.kind == "episode-collision"]
    assert {os.path.basename(p.path) for p in collisions} == {"OVA S01E01-E03", "Series S01E01-E03"}


def test_report_problems_groups_by_kind(et, capsys):
    problems = [
        et.Problem(path="a", kind="unparsable-span", detail="d1"),
        et.Problem(path="b", kind="unparsable-span", detail="d2"),
        et.Problem(path="c", kind="redundant-marker", detail="d3"),
    ]
    et.report_problems(problems)
    out = capsys.readouterr().out
    assert "3 disc(s) need attention" in out
    assert "[unparsable-span] (2)" in out
    assert "[redundant-marker] (1)" in out


def test_report_problems_silent_when_clean(et, capsys):
    et.report_problems([])
    assert capsys.readouterr().out == ""


# --------------------------------------------------------------------------- #
# Feature naming (ADR-0023): parsing ffprobe, choosing the feature, renaming it
# --------------------------------------------------------------------------- #
def title(et, file="Movie_t00.mkv", minutes=100, gb=30.0, chapters=0, audio=(6,)):
    return et.Title(file=file, seconds=minutes * 60, size=int(gb * 1e9), chapters=chapters,
                    audio_channels=tuple(audio))


def choose(et, titles, minutes=100):
    """choose_feature with TMDB listing the film at `minutes`."""
    return et.choose_feature(titles, minutes * 60)


def test_parse_real_ffprobe_output(et):
    text = (FIXTURES / "ffprobe" / "Brick_t00.json").read_text()
    t = et.parse_ffprobe("Brick_t00.mkv", text)
    assert (t.seconds // 60, t.chapters, t.audio_channels) == (109, 10, (6, 6, 2, 2, 2, 2))
    assert round(t.size / 1e9, 1) == 76.2


def test_single_title_is_the_feature(et):
    only = title(et)
    assert choose(et, [only])[0] == only


def test_biggest_title_wins(et):
    feature = title(et, "b.mkv", gb=30)
    assert choose(et, [title(et, "a.mkv", gb=2), feature, title(et, "c.mkv", gb=5)])[0] == feature


def test_playlist_with_chapters_beats_identical_raw_stream(et):
    """Brick, Mystery Men, Xanadu (UHD): the playlist and the raw stream behind
    it tie on size and length; only the playlist has chapters."""
    playlist = title(et, "Brick_t00.mkv", gb=76.2, chapters=10)
    raw = title(et, "Brick_t01.mkv", gb=76.2, chapters=0)
    assert choose(et, [playlist, raw])[0] == playlist


def test_near_tie_on_size_still_counts_as_biggest(et):
    chaptered = title(et, "b.mkv", gb=29.6, chapters=8)
    assert choose(et, [title(et, "a.mkv", gb=30.0), chaptered])[0] == chaptered


def test_audio_decides_when_no_biggest_title_has_chapters(et):
    full = title(et, "b.mkv", audio=(6, 6, 2))
    assert choose(et, [title(et, "a.mkv", audio=(6,)), full])[0] == full


def test_audio_decides_between_chaptered_ties(et):
    full = title(et, "a.mkv", chapters=10, audio=(8, 6, 2))
    assert choose(et, [full, title(et, "b.mkv", chapters=10, audio=(6, 6, 2))])[0] == full


def test_alternate_versions_are_ambiguous(et):
    """The Cabinet of Dr Caligari (UHD): two playlists, both with chapters and
    the same audio; one has music over the restoration credits -- a human choice."""
    a = title(et, "a.mkv", minutes=77, gb=58.5, chapters=10, audio=(2, 2, 6, 6))
    b = title(et, "b.mkv", minutes=77, gb=58.5, chapters=10, audio=(2, 2, 6, 6))
    assert choose(et, [a, b], minutes=76) == (None, [a, b])


def test_nothing_near_the_runtime_is_not_a_feature(et):
    """A short-film or videography disc: nothing close to the listed runtime."""
    assert choose(et, [title(et, "a.mkv", minutes=25), title(et, "b.mkv", minutes=12)]) == (None, [])


def test_runtime_tolerance_allows_a_longer_cut(et):
    cut = title(et, "a.mkv", minutes=114, chapters=12)
    assert choose(et, [cut], minutes=100)[0] == cut


def test_expected_runtime_drops_a_stitched_together_title(et):
    jumble = title(et, "a.mkv", minutes=300, gb=60, chapters=40)
    feature = title(et, "b.mkv", minutes=104, gb=30, chapters=12)
    assert choose(et, [jumble, feature], minutes=100)[0] == feature


def _rip_folder(et, tmp_path, monkeypatch, titles, served=False, runtime=(100, None)):
    """A rip folder for "Movie (2000) (UHD)" holding `titles` (probing is stubbed,
    and TMDB answers `runtime`).
    Returns (disc, extract_dir, service_dir, rip folder)."""
    extract = tmp_path / "extract"
    out_dir = extract / "Movie (2000) (UHD)"
    out_dir.mkdir(parents=True)
    for t in titles:
        (out_dir / t.file).write_bytes(b"")
    srv = tmp_path / "srv"
    srv.mkdir()
    if served:
        (srv / "Movie (2000) (UHD).mkv").write_bytes(b"")
    by_file = {t.file: t for t in titles}
    monkeypatch.setattr(et, "probe_mkv", lambda path, _ffprobe: by_file[os.path.basename(path)])
    monkeypatch.setattr(et, "tmdb_runtime", lambda *a: runtime)
    disc = et.Disc(source="src/BDMV", name="Movie (2000) (UHD)", quality=et.Quality.UHD, key="Movie (2000)")
    return disc, extract, srv, out_dir


def _name(et, disc, extract, srv, dry_run=False, token="token"):
    problems = []
    with contextlib.redirect_stdout(io.StringIO()):
        et.name_features([disc], str(extract), [str(srv)], dry_run, "ffprobe", token, problems)
    return problems


def test_feature_is_renamed_and_the_rest_left(et, tmp_path, monkeypatch):
    disc, extract, srv, out_dir = _rip_folder(et, tmp_path, monkeypatch, [
        title(et, "Movie_t00.mkv", chapters=10), title(et, "Movie_t01.mkv")])
    assert _name(et, disc, extract, srv) == []
    assert sorted(p.name for p in out_dir.iterdir()) == ["Movie (2000) (UHD).mkv", "Movie_t01.mkv"]


def test_dry_run_renames_nothing(et, tmp_path, monkeypatch):
    disc, extract, srv, out_dir = _rip_folder(et, tmp_path, monkeypatch, [title(et, "Movie_t00.mkv")])
    _name(et, disc, extract, srv, dry_run=True)
    assert [p.name for p in out_dir.iterdir()] == ["Movie_t00.mkv"]


def test_unclear_feature_is_reported_not_renamed(et, tmp_path, monkeypatch):
    disc, extract, srv, out_dir = _rip_folder(et, tmp_path, monkeypatch, [
        title(et, "Movie_t00.mkv", chapters=10), title(et, "Movie_t01.mkv", chapters=10)])
    problems = _name(et, disc, extract, srv)
    assert [p.kind for p in problems] == ["feature-not-named"]
    assert "Movie_t00.mkv: 1:40:00" in problems[0].detail
    assert sorted(p.name for p in out_dir.iterdir()) == ["Movie_t00.mkv", "Movie_t01.mkv"]


def test_served_movie_is_not_renamed_again(et, tmp_path, monkeypatch):
    """After the feature moves to the service folder, the leftover duplicate
    must not be picked and named as the feature."""
    disc, extract, srv, out_dir = _rip_folder(et, tmp_path, monkeypatch, [title(et, "Movie_t01.mkv")], served=True)
    assert _name(et, disc, extract, srv) == []
    assert [p.name for p in out_dir.iterdir()] == ["Movie_t01.mkv"]


def test_unreadable_title_is_reported(et, tmp_path, monkeypatch):
    disc, extract, srv, out_dir = _rip_folder(et, tmp_path, monkeypatch, [title(et, "Movie_t00.mkv")])
    def fail(path, _ffprobe):
        raise et.subprocess.CalledProcessError(1, ["ffprobe", path])
    monkeypatch.setattr(et, "probe_mkv", fail)
    assert [p.kind for p in _name(et, disc, extract, srv)] == ["feature-not-named"]
    assert [p.name for p in out_dir.iterdir()] == ["Movie_t00.mkv"]


def test_no_tmdb_key_names_nothing(et, tmp_path, monkeypatch):
    disc, extract, srv, out_dir = _rip_folder(et, tmp_path, monkeypatch, [title(et, "Movie_t00.mkv")])
    problems = _name(et, disc, extract, srv, token=None)
    assert [p.kind for p in problems] == ["feature-not-named"]
    assert "no TMDB key" in problems[0].detail
    assert [p.name for p in out_dir.iterdir()] == ["Movie_t00.mkv"]


def test_film_not_found_on_tmdb_names_nothing(et, tmp_path, monkeypatch):
    disc, extract, srv, out_dir = _rip_folder(et, tmp_path, monkeypatch, [title(et, "Movie_t00.mkv")],
                                              runtime=(None, 'TMDB has no film titled "Movie" from 2000'))
    problems = _name(et, disc, extract, srv)
    assert [p.kind for p in problems] == ["feature-not-named"]
    assert [p.name for p in out_dir.iterdir()] == ["Movie_t00.mkv"]


def test_title_and_year_from_disc_name(et):
    disc = et.Disc(source="s", name="Seven Samurai (1954) (Criterion Collection) (HD)",
                   quality=et.Quality.HD, key="k")
    assert et._title_and_year(disc) == ("Seven Samurai", 1954)


def _tmdb(et, monkeypatch, results, runtime=110):
    """Stand in for TMDB: `results` for a search, `runtime` for any film."""
    def get(path, token, **query):
        return {"results": results} if path == "/search/movie" else {"runtime": runtime}
    monkeypatch.setattr(et, "_tmdb_get", get)


def test_tmdb_runtime_matches_title_ignoring_punctuation(et, monkeypatch):
    _tmdb(et, monkeypatch, [
        {"id": 234, "title": "The Cabinet of Dr. Caligari", "release_date": "1920-02-27"},
    ], runtime=76)
    assert et.tmdb_runtime("The Cabinet of Dr Caligari", 1920, "t") == (76, None)


def test_tmdb_runtime_ignores_similar_titles(et, monkeypatch):
    _tmdb(et, monkeypatch, [
        {"id": 9270, "title": "Brick", "release_date": "2006-03-31"},
        {"id": 605846, "title": "Building Brick", "release_date": "2006-09-21"},
    ])
    assert et.tmdb_runtime("Brick", 2006, "t") == (110, None)


def test_tmdb_runtime_matches_original_title(et, monkeypatch):
    _tmdb(et, monkeypatch, [
        {"id": 1, "title": "Spirited Away", "original_title": "Sen to Chihiro no Kamikakushi",
         "release_date": "2001-07-20"},
    ], runtime=125)
    assert et.tmdb_runtime("Sen to Chihiro no Kamikakushi", 2001, "t") == (125, None)


def test_tmdb_two_films_with_the_same_title_is_unclear(et, monkeypatch):
    _tmdb(et, monkeypatch, [
        {"id": 1, "title": "Twins", "release_date": "1988-12-09"},
        {"id": 2, "title": "Twins", "release_date": "1988-01-01"},
    ])
    minutes, why = et.tmdb_runtime("Twins", 1988, "t")
    assert minutes is None and "2 films" in why


def test_tmdb_no_match_is_unclear(et, monkeypatch):
    _tmdb(et, monkeypatch, [{"id": 1, "title": "Brick", "release_date": "2019-01-01"}])
    minutes, why = et.tmdb_runtime("Brick", 2006, "t")
    assert minutes is None and "no film" in why


def test_tmdb_key_file_is_relative_to_config(et, tmp_path, monkeypatch):
    config_dir = tmp_path / "repo"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text(
        "extract_dir: /x\nmovie_service_dirs: []\ntelevision_service_dirs: []\n"
        "tmdb_key_file: secrets/tmdb-key\n")
    monkeypatch.chdir(tmp_path)  # run from somewhere else
    config = et.load_config(str(config_dir / "config.yaml"))
    assert config.tmdb_key_file == str(config_dir / "secrets" / "tmdb-key")
