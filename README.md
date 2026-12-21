# extract-titles

Turns a library of disc backups into a streamable collection. `extract_titles.py`
walks a folder of DVD `.iso` files and Blu-ray / UHD `BDMV` folders, works out
which discs still need ripping, keeps only the best copy of each film, rips it to
MKV with [`makemkvcon`](https://www.makemkv.com/), and names the feature film so
it's ready to serve. It handles movies and Television, and reports any disc it
can't fully handle instead of silently skipping it.

## Requirements

- Python 3 with PyYAML (`sudo apt install python3-yaml`)
- [MakeMKV](https://www.makemkv.com/)'s `makemkvcon`
- `ffprobe` (from ffmpeg) and a TMDB read access token (free; themoviedb.org →
  Settings → API), for naming movie features

## Configuration

Copy `config.yaml.example` to `config.yaml` (not committed) and fill in your
paths:

| Key | Meaning |
| --- | --- |
| `extract_dir` | Where rips are written. |
| `movie_service_dirs` | Folders of served movies; a disc already served there isn't ripped again. |
| `television_service_dirs` | Folders of served Television shows; likewise. |
| `makemkvcon_path` | Optional; default `/usr/bin/makemkvcon`. |
| `ffprobe_path` | Optional; default `/usr/bin/ffprobe`. |
| `tmdb_key_file` | File holding the TMDB token, relative to `config.yaml` (e.g. `secrets/tmdb-key`; `secrets/` is gitignored). Without it, features aren't named. |

## Usage

```bash
# Preview: what would be ripped and named, and any problems. Writes nothing.
./extract_titles.py --dry-run /mnt/discs/Movies

# Rip, then name each movie's feature <disc name>.mkv
./extract_titles.py /mnt/discs/Movies
```

The script never deletes rip output, and re-running is always safe: discs already
extracted or served are skipped. [docs/workflow.md](docs/workflow.md) covers the
whole routine, from backing up discs to clearing out rip folders, and what to do
about each problem it reports.

## Disc naming

Discs are recognized by name alone, so names must follow a convention: the title,
then a quality marker, `(UHD)`, `(HD)` or `(SD)`. Blu-ray and UHD discs are
folders containing `BDMV/`; DVDs are `.iso` files.

```
Movies/
├── Blade Runner (1982) (UHD)/                 └─ BDMV/...
├── Seven Samurai (1954) (Criterion Collection) (HD)/  └─ BDMV/...
├── The Thing (1982) (SD).iso
├── Akira (1988) (Broken) (HD)/                # skipped: (Broken)
└── Dune (1984) (Extended Edition) (HD)/       # skipped: special edition
```

Include the year: it's how the film is found on TMDB. A Television show is a
folder carrying the quality marker, with one disc per episode range:

```
Television/
├── Chernobyl (UHD)/
│   ├── Chernobyl S01E01-E03/        └─ BDMV/...
│   └── Chernobyl S01E04-E05/        └─ BDMV/...
└── Twin Peaks (HD)/
    ├── Twin Peaks S01E01-E03/       └─ BDMV/...   # inherits (HD)
    └── Twin Peaks S00E01 (UHD)/     └─ BDMV/...   # per-disc override
```

Specials and home video use season 0 (`S00Exx`). The full rules, what gets
skipped, how served files must be named, and common mistakes are in
[docs/naming.md](docs/naming.md).

## Documentation

- [docs/naming.md](docs/naming.md) — the naming rules for discs and served files
- [docs/workflow.md](docs/workflow.md) — the ripping routine, fixing problems,
  troubleshooting
- [docs/architecture.md](docs/architecture.md) — how each phase works: discovery,
  deduplication, extraction, feature naming, Television
- [docs/adr/](docs/adr/README.md) — architecture decision records: why it works
  that way
- [docs/testing.md](docs/testing.md) — how the tests work and how to refresh the
  library snapshots they use
- [docs/todo.md](docs/todo.md) — open work

## Testing

```bash
python3 -m pytest tests/
```
