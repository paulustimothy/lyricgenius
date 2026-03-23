# Lyricwordlist

A fast wordlist generator that scrapes song lyrics from the [Genius API](https://genius.com/) and transforms them into password-cracking wordlists.

## Why?

Tools like [lyricpass](https://github.com/initstring/lyricpass) rely on scraping lyrics.com, which has become unreliable — pages return empty results, popular artists get blocked, and the HTML structure changes frequently, breaking scrapers. **Lyricwordlist** was built as a modern replacement using the Genius API, which is fast, reliable, and has a massive song catalog.

## Installation

```bash
pip install lyricsgenius tqdm
# or you can install within a python venv
```

You'll need a **free Genius API token**. Get one at [genius.com/api-clients](https://genius.com/api-clients).

## Usage

```bash
# Basic usage — generates phrases + words for an artist
python3 lyricwordlist.py -a "Adele" -t YOUR_TOKEN

# Limit to top 30 songs (faster)
python3 lyricwordlist.py -a "Adele" --max-songs 30

# Only generate individual words (useful for hashcat rule attacks)
python3 lyricwordlist.py -a "Adele" -t YOUR_TOKEN --output-format words

# Only generate phrases
python3 lyricwordlist.py -a "Adele" -t YOUR_TOKEN --output-format phrases

# Multiple artists from a file
python3 lyricwordlist.py -i artists.txt -t YOUR_TOKEN

# Skip cache for a fresh fetch
python3 lyricwordlist.py -a "Adele" -t YOUR_TOKEN --no-cache

# Custom phrase length range
python3 lyricwordlist.py -a "Adele" -t YOUR_TOKEN --min 4 --max 100
```

## Output

The tool generates up to three files:

| File | Description |
|---|---|
| `raw-lyrics-<artist>.txt` | Raw cleaned lyrics, one line per line |
| `wordlist-phrases-<artist>.txt` | Cleaned passphrase wordlist (lowercase, deduped, with variants) |
| `wordlist-words-<artist>.txt` | Individual words extracted from lyrics (4+ characters) |

## Options

| Flag | Description | Default |
|---|---|---|
| `-a, --artist` | Artist name to search | — |
| `-i, --infile` | File with one artist per line | — |
| `-t, --token` | Genius API token | `GENIUS_API_TOKEN` env var |
| `--min` | Minimum phrase length | 8 |
| `--max` | Maximum phrase length | 60 |
| `--max-songs` | Limit songs per artist (0 = all) | all |
| `--output-format` | `phrases`, `words`, or `both` | `both` |
| `--no-cache` | Disable lyric caching | off |

## Inspired By

[lyricpass](https://github.com/initstring/lyricpass) by initstring — a great tool that scraped lyrics.com for passphrase generation. LyricWordlist was built as a modern replacement using the Genius API after lyrics.com became unreliable for scraping.
