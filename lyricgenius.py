#!/usr/bin/env python3
"""
Lyric Wordlist Generator - Generates password wordlists from artist lyrics.

Usage:
    python lyricwordlist.py -a "Adele" -t YOUR_TOKEN
    python lyricwordlist.py -a "Adele" --max-songs 30 --output-format both
    python lyricwordlist.py -i artists.txt --output-format words
    GENIUS_API_TOKEN=xxx python lyricwordlist.py -a "Adele"

Get your free Genius API token at: https://genius.com/api-clients
"""

import argparse
import json
import logging
import os
import re
import signal
import sys
import time

import lyricsgenius
from tqdm import tqdm

CACHE_DIR = ".lyric_cache"

SKIP_PATTERN = re.compile(
    r'(?:\b(?:remix|live|instrumental|karaoke|demo|deluxe)\b'
    r'|acoustic version|radio edit|remaster(?:ed)?|bonus track)',
    re.IGNORECASE,
)

TRAILING_JUNK = re.compile(
    r'\d*Embed$|You might also like|See .* LiveGet tickets'
    r'|.*Translations.*|.*Contributors.*',
    re.IGNORECASE,
)

SECTION_HEADER = re.compile(r'^\[.*?\]$')
ALLOWED_CHARS = re.compile(r"[^a-zA-Z0-9 '&]")
PARENTHETICAL = re.compile(r'\(.*?\)')
ACCENT_MAP = [
    ('[àáâãäå]', 'a'), ('[èéêë]', 'e'), ('[ìíîï]', 'i'),
    ('[òóôõö]', 'o'), ('[ùúûü]', 'u'), ('[ñ]', 'n'),
]

phrases_so_far = set()
words_so_far = set()
raw_lines_so_far = []
output_files = {}


def parse_args():
    parser = argparse.ArgumentParser(
        description="Lyric-based wordlist generator (Genius API)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("-a", "--artist", type=str, help="Single artist name")
    group.add_argument("-i", "--infile", type=str, help="File with one artist per line")
    parser.add_argument("-t", "--token", type=str,
                        help="Genius API token (or set GENIUS_API_TOKEN env var)")
    parser.add_argument("--min", type=int, default=8, help="Min phrase length (default: 8)")
    parser.add_argument("--max", type=int, default=60, help="Max phrase length (default: 60)")
    parser.add_argument("--max-songs", type=int, default=None,
                        help="Limit songs per artist (default: all, 0 = all)")
    parser.add_argument("--output-format", choices=["phrases", "words", "both"],
                        default="both", help="Output mode (default: both)")
    parser.add_argument("--no-cache", action="store_true", help="Disable lyric caching")
    return parser.parse_args()


def handle_interrupt(sig, frame):
    print("\n\n[!] Interrupted! Saving progress...")
    save_output()
    sys.exit(0)


def save_output():
    if "phrases" in output_files and phrases_so_far:
        with open(output_files["phrases"], 'w', encoding='utf-8') as f:
            f.write('\n'.join(sorted(phrases_so_far)) + '\n')
    if "words" in output_files and words_so_far:
        with open(output_files["words"], 'w', encoding='utf-8') as f:
            f.write('\n'.join(sorted(words_so_far)) + '\n')
    if "raw" in output_files and raw_lines_so_far:
        with open(output_files["raw"], 'w', encoding='utf-8') as f:
            f.write('\n'.join(raw_lines_so_far) + '\n')


def clean_lyric_line(line):
    line = line.strip()
    if not line:
        return None
    if SECTION_HEADER.match(line):
        return None
    if TRAILING_JUNK.search(line):
        return None
    line = PARENTHETICAL.sub('', line).strip()
    return line if line else None


def make_phrases(line, min_len, max_len):
    results = []
    line = line.lower()
    line = re.sub(r'[-_]', ' ', line)
    for pattern, repl in ACCENT_MAP:
        line = re.sub(pattern, repl, line)
    line = ALLOWED_CHARS.sub('', line)
    line = re.sub(r'\s{2,}', ' ', line).strip()
    if not line:
        return results

    candidates = [line]
    if "'" in line:
        candidates.append(line.replace("'", ""))
    if ' and ' in line:
        candidates.append(line.replace(' and ', ' & '))
    if '&' in line:
        candidates.append(re.sub(r'\s*&\s*', ' and ', line))

    for c in candidates:
        c = c.strip()
        if min_len <= len(c) <= max_len:
            results.append(c)
    return results


def extract_words(line, min_word_len=4):
    words = set()
    line = line.lower()
    for pattern, repl in ACCENT_MAP:
        line = re.sub(pattern, repl, line)
    for word in re.split(r'[^a-zA-Z0-9\']', line):
        word = word.strip("'")
        if len(word) >= min_word_len:
            words.add(word)
    return words


def load_cache(artist_name, max_songs):
    suffix = f"_{max_songs}" if max_songs else "_all"
    cache_file = os.path.join(
        CACHE_DIR, re.sub(r'[^a-z0-9]', '_', artist_name.lower()) + suffix + ".json"
    )
    if os.path.exists(cache_file):
        with open(cache_file, encoding='utf-8') as f:
            data = json.load(f)
        return data, cache_file
    return None, cache_file


def save_cache(cache_file, data):
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(cache_file, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)


def fetch_artist_lyrics(genius, artist_name, max_songs, use_cache=True):
    if use_cache:
        cached, cache_file = load_cache(artist_name, max_songs)
        if cached is not None:
            print(f"[+] Using cached lyrics for '{artist_name}' ({len(cached['songs'])} songs)")
            return cached["lines"], cached["stats"]

    # Step 1: Find the artist ID via search
    response = genius.search(artist_name)
    hits = response.get("hits", [])

    artist_id = None
    for hit in hits:
        primary = hit["result"]["primary_artist"]
        if primary["name"].lower() == artist_name.lower():
            artist_id = primary["id"]
            break

    if not artist_id and hits:
        artist_id = hits[0]["result"]["primary_artist"]["id"]

    if not artist_id:
        print(f"[!] Artist '{artist_name}' not found, skipping")
        return [], {"found": 0, "kept": 0, "skipped": 0}

    sort_order = "popularity" if max_songs and max_songs <= 30 else "title"

    # Step 2: Collect all song entries via pagination
    song_list = []
    page = 1
    while True:
        request = genius.artist_songs(artist_id, sort=sort_order, per_page=50, page=page)
        songs = request.get("songs", [])
        if not songs:
            break
        song_list.extend(songs)
        if max_songs and len(song_list) >= max_songs:
            song_list = song_list[:max_songs]
            break
        page = request.get("next_page")
        if page is None:
            break

    if not song_list:
        print(f"[!] No songs found for '{artist_name}'")
        return [], {"found": 0, "kept": 0, "skipped": 0}

    # Step 3: Fetch lyrics one by one with real progress bar
    all_lines = []
    seen_titles = set()
    skipped = 0
    kept = 0

    for song_data in tqdm(song_list, desc=f"  Fetching {artist_name}", unit="song"):
        title = song_data.get("title", "").strip()

        # Skip remixes, live versions, etc.
        if SKIP_PATTERN.search(title):
            skipped += 1
            continue

        # Deduplicate by normalized title
        norm = re.sub(r'[^a-z0-9]', '', title.lower())
        if norm in seen_titles:
            skipped += 1
            continue
        seen_titles.add(norm)

        try:
            lyrics = genius.lyrics(song_url=song_data["url"])
        except Exception:
            skipped += 1
            continue

        if not lyrics:
            skipped += 1
            continue

        for raw_line in lyrics.split('\n'):
            cleaned = clean_lyric_line(raw_line)
            if cleaned:
                all_lines.append(cleaned)
        kept += 1

    stats = {"found": len(song_list), "kept": kept, "skipped": skipped}

    if use_cache:
        _, cache_file = load_cache(artist_name, max_songs)
        save_cache(cache_file, {
            "songs": list(seen_titles),
            "lines": all_lines,
            "stats": stats,
        })

    return all_lines, stats


def sanitize_filename(name):
    return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')


def unique_filename(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 1
    while os.path.exists(f"{base}-{n}{ext}"):
        n += 1
    return f"{base}-{n}{ext}"


def main():
    args = parse_args()
    signal.signal(signal.SIGINT, handle_interrupt)

    token = args.token or os.environ.get("GENIUS_API_TOKEN")
    if not token:
        print("[!] Genius API token required. Use --token or set GENIUS_API_TOKEN env var")
        print("    Get one free at https://genius.com/api-clients")
        sys.exit(1)

    max_songs = args.max_songs if args.max_songs else None

    logging.getLogger('lyricsgenius').setLevel(logging.WARNING)

    genius = lyricsgenius.Genius(token, retries=3)

    if args.artist:
        artists = [args.artist]
        tag = sanitize_filename(args.artist)
    else:
        with open(args.infile, encoding="utf-8") as f:
            artists = [line.strip() for line in f if line.strip()]
        if len(artists) <= 3:
            tag = "-".join(sanitize_filename(a) for a in artists)
        else:
            tag = "multi"

    global output_files
    output_files["raw"] = unique_filename(f"raw-lyrics-{tag}.txt")
    if args.output_format in ("phrases", "both"):
        output_files["phrases"] = unique_filename(f"wordlist-phrases-{tag}.txt")
    if args.output_format in ("words", "both"):
        output_files["words"] = unique_filename(f"wordlist-words-{tag}.txt")

    global phrases_so_far, words_so_far, raw_lines_so_far

    all_stats = []
    start_time = time.time()

    for name in artists:
        print(f"\n[*] Searching for '{name}'...")
        lines, stats = fetch_artist_lyrics(
            genius, name, max_songs, use_cache=not args.no_cache
        )
        stats["artist"] = name
        all_stats.append(stats)
        raw_lines_so_far.extend(lines)

        for line in lines:
            if args.output_format in ("phrases", "both"):
                phrases_so_far.update(make_phrases(line, args.min, args.max))
            if args.output_format in ("words", "both"):
                words_so_far.update(extract_words(line))

    elapsed = time.time() - start_time
    save_output()

    print("\n" + "=" * 50)
    print("  SUMMARY")
    print("=" * 50)

    for s in all_stats:
        print(f"  {s['artist']}: {s['found']} found, {s['kept']} kept, {s['skipped']} skipped")

    print(f"\n  Raw lyric lines : {len(raw_lines_so_far):,}")
    if "phrases" in output_files:
        print(f"  Unique phrases  : {len(phrases_so_far):,}  ->  {output_files['phrases']}")
    if "words" in output_files:
        print(f"  Unique words    : {len(words_so_far):,}  ->  {output_files['words']}")
    print(f"  Raw lyrics      : {output_files['raw']}")

    mins, secs = divmod(int(elapsed), 60)
    print(f"  Time elapsed    : {mins}m {secs}s")
    print("=" * 50)
    print("[+] Done!")


if __name__ == "__main__":
    main()
