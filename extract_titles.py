#!/usr/bin/python

import os
import subprocess
import shlex
import time

# Set to false to preview extraction operations
do_it = False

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

def makemkvcon(input_path, output_path):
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
    if do_it:
        print(f"Running: {' '.join(args)}")

        # exist_ok=False because we only re-extract if it's missing
        os.makedirs(temp_path)

        # run makemkvcon
        subprocess.run(args, check=True)

        # give the filesystem some time to settle
        time.sleep(10)

        # rename temp_path to output_path
        os.rename(temp_path, output_path)

collection_strings = [
    " (Criterion Collection)"
]

def sanitize_title(title):
    for collection in collection_strings:
        index = title.find(collection)
        if index != -1:
            result = title[:index] + title[index + len(collection):]
            return result

    return title

uhd_titles = {}
hd_titles = {}
sd_titles = {}

def discover_title(path):
    if '(Broken)' in path:
        print(f'Skipping Broken Disc {path}...')
        return True
    if '(Bonus Disc)' in path:
        print(f'Skipping Bonus Disc {path}...')
        return True
    if '(Fullscreen)' in path:
        print(f'Skipping Fullscreen {path}...')
        return True
    if '(Interactive)' in path:
        print(f'Skipping Interactive {path}...')
        return True
    if '(Side A)' in path or '(Side B)' in path:
        print(f'Skipping Dual-sided {path}...')
        return True
    if '(3D)' in path or ' Cut)' in path or ' Edition)' in path or ' Version)' in path:
        print(f'Skipping Special Edition {path}...')
        return True

    if os.path.isdir(os.path.join(path, "BDMV")):
        if '(HD)' in path:
            print(f'Found HD Blu-ray: {path}...')
            if '(HD)' in path:
                i = path.find('(HD)')
                key = path[:i]
                key = key.strip()
            key = sanitize_title(key)
            hd_titles[ key ] = path
            return True
        if '(UHD)' in path:
            print(f'Found UHD Blu-ray: {path}...')
            i = path.find('(UHD)')
            key = path[:i]
            key = key.strip()
            key = sanitize_title(key)
            uhd_titles[ key ] = path
            return True
    else:
        if '.iso' in path:
            print(f'Found DVD: {path}...')
            key = path.removesuffix('.iso')
            if '(SD)' in key:
                i = key.find('(SD)')
                key = key[:i]
                key = key.strip()
            key = sanitize_title(key)
            sd_titles[ key ] = path
            return True

    return False

def discover_dir(path):
    items = os.listdir(path)
    print(f'\nFound {len(items)} entries in {path} to consider')
    for name in items:
        if name[0] == '.':
            continue

        child_path = os.path.join(path, name)
        if discover_title(child_path):
            continue

        if os.path.isdir(child_path):
            discover_dir(child_path)

def main():
    os.makedirs(EXTRACT_DIR, exist_ok=True)

    #
    # trawl the contents of the directory discover discs
    #
    discover_dir(BACKUP_DIR)

    #
    # trawl the discovered discs and prioritize higher quality discs
    #  UHD over Blu-ray
    #  Blu-ray over DVD
    #
    extract_titles = {}
    for key, value in uhd_titles.items():
        if key not in extract_titles:
            print(f'Queuing {key} with {value}')
            extract_titles[ key ] = value
        else:
            print(f'Skipping duplicate uhd title: {key}: {value}')
    for key, value in hd_titles.items():
        if key not in extract_titles:
            print(f'Queuing {key} with {value}')
            extract_titles[ key ] = value
        else:
            print(f'Skipping duplicate bdr title: {key}: {value}')
    for key, value in sd_titles.items():
        if key not in extract_titles:
            print(f'Queuing {key} with {value}')
            extract_titles[ key ] = value
        else:
            print(f'Skipping duplicate dvd title: {key}: {value}')
    print(f'Found {len(extract_titles)} titles after deduplication across format\n')

    #
    # traverse the queue of titles and extract the discs that are not already extracted or in service
    #
    extract_items = extract_titles.values()
    extract_items = sorted(extract_items)
    index = 0
    count = len(extract_items)
    extracted = False
    for name in extract_items:
        index += 1
        full_path = os.path.join(BACKUP_DIR, name)
        if name.lower().endswith(".iso"):
            movie_name = os.path.splitext(name)[0]
            if os.path.isdir(full_path):
                video_ts_path = os.path.join(full_path, "VIDEO_TS")
                if os.path.isdir(video_ts_path):
                    full_path = video_ts_path
        else:
            bdmv_path = os.path.join(full_path, "BDMV")
            # if the folder contains BDMV
            if os.path.isdir(bdmv_path):
                movie_name = os.path.basename(full_path)
                full_path = bdmv_path
            else:
                print(f'{index} of {count}: Skipping {full_path}: Unknown format (folder with no BDMV/?)')
                continue

        out_dir = os.path.join(EXTRACT_DIR, movie_name)
        if os.path.isdir(out_dir):
            # print(f"{index} of {count}: Skipping {movie_name}: Already extracted")
            continue

        srv = False
        for srv_dir in SERVICE_DIRS:
            srv_file = os.path.join(srv_dir, movie_name + ".mkv")
            # print(srv_file)
            if os.path.isfile(srv_file):
                # print(f"{index} of {count}: Skipping {movie_name}: Already serving")
                srv = True
                continue

        if srv:
            continue

        try:
            extracted = True
            print(f"{index} of {count}: Extract {movie_name} from {full_path}")
            makemkvcon(full_path, out_dir)
        except subprocess.CalledProcessError as e:
            print(f"Error extracting {name}: {e}")

    if not extracted:
        print("Nothing to do!")

if __name__ == "__main__":
    main()
