# Workflow

The routine for turning newly backed-up discs into served files, and what to do
when the script reports a problem.

## Ripping a batch of movies

1. **Back up the discs** into the movies folder of the discs share, named by the
   [naming rules](naming.md): `<Title> (<Year>) (UHD|HD|SD)`.
   The script reads this share only, so it can be mounted read-only.
2. **Preview** with `--dry-run`. It lists every disc it would rip, which copy wins
   when you have several formats, the features it would name in folders already
   ripped, and the problems report. Nothing is written.

   ```bash
   ./extract_titles.py --dry-run /mnt/discs/Movies
   ```

3. **Run** it. Each disc rips into `<extract_dir>/<disc name>/`, and its feature is
   renamed to `<disc name>.mkv`. Expect a few hours for a handful of UHD discs on a
   NAS with spinning disks.

   ```bash
   ./extract_titles.py /mnt/discs/Movies
   ```

4. **Check each feature** and resolve anything in the problems report (below).
5. **Move each `<disc name>.mkv`** into a service folder (one of
   `movie_service_dirs`). From then on the disc counts as served and won't be
   ripped again, even if its rip folder is cleared out.
6. **Clear out the rip folders** once the features are verified. What's left is
   usually a second copy of the feature (the raw stream behind the playlist) or
   alternate versions. The master disc images are kept, so nothing is lost.

Re-running at any point is safe: discs already extracted or served are skipped,
and only rip folders without a named feature are looked at again.

## Ripping Television

Television discs rip the same way, into `<extract_dir>/<Show (Q)>/<disc>/`. Each
disc's name must carry its episode range (`Show S01E05-E08`); see the
[naming rules](naming.md). The script doesn't identify
episodes yet, so rename the ripped titles to `<Show> SxxEyy.mkv` by hand and move
them into the show's service folder.

## Fixing problems

| Problem | What to do |
| --- | --- |
| `feature-not-named` | The report lists each candidate's length, size, chapters and audio. Watch the close ones, then rename the right title to `<disc name>.mkv` yourself. Common causes: two cuts of the film (The Cabinet of Dr Caligari had a version with music over the restoration credits), no TMDB key, or a disc name TMDB can't match (check the title and year). |
| `extract-failed` | Read the `makemkvcon` error in the output. If it couldn't start at all, see [Troubleshooting](#troubleshooting). Re-run once fixed; partial output is kept in the `.temp` folder. |
| `stale-temp` | A `.temp` folder from an interrupted or failed rip. Check what's in it, delete it, and re-run. |
| `unresolved-fidelity` | Add `(UHD)` or `(HD)` to the disc folder's name. |
| `unparsable-span` | Add the episode range to the Television disc's name (`Show S01E05-E08`). Until then it rips on every run. |
| `episode-collision` | Two discs in a show claim the same episodes: a misfiled show (split the folder), an off-by-one range (fix the names), or the same discs in two audio formats (decide which to keep). |
| `redundant-marker` | Optional: drop the disc's quality marker, since the show folder already says it. |

The script exits with status 1 when a rip didn't complete (`extract-failed` or
`stale-temp`).

## Troubleshooting

- **`makemkvcon` won't start** (`error while loading shared libraries:
  libavcodec.so.NN`): MakeMKV was built from source against an older ffmpeg, and a
  system upgrade replaced it. Rebuild `makemkv-oss` (`./configure && make &&
  sudo make install`; needs `libavcodec-dev`), and `makemkv-bin` if the versions
  must match. Check with `ldd /usr/bin/makemkvcon | grep "not found"`.
- **`ERROR: config file not found`**: copy `config.yaml.example` to `config.yaml`
  next to the script and fill in the paths.
- **Every feature is reported as `feature-not-named`, "no TMDB key"**: set
  `tmdb_key_file` in `config.yaml`. A relative path is relative to `config.yaml`.
- **"Scsi error - NOT READY:MEDIUM NOT PRESENT"** in the output is harmless:
  MakeMKV checks the optical drive at startup even when reading files.
