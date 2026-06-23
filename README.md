# media-library

A tool for managing a physical disc backup library and turning it into a
streamable collection. `extract_titles.py` trawls a directory of disc backups
(DVD ISOs and Blu-ray / UHD `BDMV` folders), figures out which discs are worth
ripping, deduplicates the same movie across formats, and rips each title to MKV
with [`makemkvcon`](https://www.makemkv.com/).

## What it does

The script runs in three phases:

1. **Discover** — recursively walk `BACKUP_DIR`, classifying each entry as a
   disc, skipping it, or descending into it.
2. **Deduplicate** — the same movie may exist as DVD, Blu-ray, and UHD. Keep
   only the highest-quality copy, preferring **UHD > Blu-ray (HD) > DVD (SD)**.
3. **Extract** — for each surviving title, rip all titles to MKV with
   `makemkvcon`, unless that movie has already been extracted or is already
   being served.

### 1. Discovery

`discover_dir()` lists a directory and, for every non-hidden entry, calls
`discover_title()`:

- If it recognizes the entry as a disc, the walk does **not** descend into it.
- If `discover_title()` returns `False` and the entry is a directory, the walk
  recurses into it.

`discover_title()` classifies a path purely from its **name** (all checks are
substring matches against the full path) and from whether it contains a `BDMV`
subfolder:

| Condition                              | Result                          |
| -------------------------------------- | ------------------------------- |
| contains a `BDMV/` subdir + `(UHD)`    | UHD title                       |
| contains a `BDMV/` subdir + `(HD)`     | Blu-ray (HD) title              |
| path contains `.iso` (no `BDMV/`)      | DVD (SD) title                  |
| anything else                          | not a disc — recurse if a dir   |

Discs whose path contains any of the following markers are **skipped** before
classification:

| Marker                       | Reason                          |
| ---------------------------- | ------------------------------- |
| `(Broken)`                   | known-bad disc                  |
| `(Bonus Disc)`               | extras, not the feature         |
| `(Fullscreen)`               | prefer widescreen               |
| `(Interactive)`              | menu/interactive disc           |
| `(Side A)` / `(Side B)`      | dual-sided disc                 |
| `(3D)`                       | 3D variant                      |
| ` Cut)` / ` Edition)` / ` Version)` | special editions (e.g. Director's Cut) |

### 2. Title keys and deduplication

Each disc is stored under a **key** so that the same movie in different formats
collapses to one entry. The key is the part of the path **before** the quality
marker (`(UHD)`, `(HD)`, `(SD)`), stripped of surrounding whitespace, with
` (Criterion Collection)` removed (`sanitize_title()`).

Example — these three all produce the key `Blade Runner`:

```
Blade Runner (UHD)/BDMV/...
Blade Runner (HD)/BDMV/...
Blade Runner (SD).iso
```

During deduplication the UHD copy wins, then HD, then SD.

### 3. Extraction

For each deduplicated title:

- DVDs: rip from `iso:<path>` (or `VIDEO_TS/` if the entry is an unpacked
  folder).
- Blu-ray / UHD: rip from `file:<path>/BDMV`.
- **Skip** if the movie already exists in `EXTRACT_DIR`, or if a
  `<title>.mkv` already exists in any of the `SERVICE_DIRS`.

Output is written to a `<title>.temp` folder first and only renamed to the final
name once `makemkvcon` succeeds, so an interrupted rip never looks complete.

## Configuration

Edit the constants at the top of `extract_titles.py`:

| Constant       | Meaning                                                        |
| -------------- | -------------------------------------------------------------- |
| `do_it`        | **Dry-run switch.** `False` (default) only prints what it would do; `True` actually rips. |
| `MAKEMKVCON`   | Path to the `makemkvcon` executable.                           |
| `BACKUP_DIR`   | Root folder of disc backups to scan (default `.`).             |
| `EXTRACT_DIR`  | Where ripped MKVs are written.                                 |
| `SERVICE_DIRS` | Folders of already-served titles; used to skip re-ripping.     |
| `collection_strings` | Substrings stripped from titles (e.g. ` (Criterion Collection)`). |

### Safety notes

- The script **never deletes** files. If a `<title>.temp` folder already exists
  it refuses to re-rip and asks you to remove it manually.
- With `do_it = False` nothing is written or ripped — run it this way first to
  preview the plan.

## Usage

```bash
# Preview (do_it = False): prints what would be discovered and ripped
./extract_titles.py

# Real run: set do_it = True in the script, then
./extract_titles.py
```

## Library naming convention

Because classification is driven entirely by names, the library must follow a
convention. A title folder/file is named:

```
<Movie Title> (<QUALITY>)[ (<other markers>)]
```

where `<QUALITY>` is `UHD`, `HD`, or `SD`. Blu-ray/UHD titles are folders
containing a `BDMV/` subdirectory; DVDs are `.iso` files (or folders containing
`VIDEO_TS/`).

```
Library/
├── Blade Runner (UHD)/
│   └── BDMV/...
├── Seven Samurai (Criterion Collection) (HD)/
│   └── BDMV/...
├── The Thing (SD).iso
├── Akira (Broken) (HD)/        # skipped: (Broken)
└── Dune (Extended Edition) (HD)/   # skipped: " Edition)"
```

## Testing

See [TESTING.md](TESTING.md) for the recommended directory-fixture format and
how the test suite reconstructs a throwaway library to exercise discovery and
deduplication.
