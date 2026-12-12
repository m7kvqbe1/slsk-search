# slsk-search

Searches the Soulseek network for every line in a text file and writes ranked results to JSON and CSV. It's built on [aioslsk](https://github.com/JurgenR/aioslsk), a Python implementation of the reverse-engineered Soulseek protocol.

It only searches and reports. It never downloads anything and shares nothing. Use it to find material you're allowed to have: freely licensed releases, public-domain recordings, or your own uploads.

## Setup

```sh
uv sync
```

You need a Soulseek account. If the username doesn't exist yet, the server registers it on your first login with whatever password you supply.

```sh
export SLSK_USERNAME=your-name
export SLSK_PASSWORD=your-password
```

If these aren't set, the tool asks for them when it starts.

## Usage

Put one search per line in a file. Blank lines and lines starting with `#` are ignored, and duplicates are removed.

```text
# queries.txt
Kevin MacLeod - Monkeys Spinning Monkeys
Josh Woodward - Swansong
```

```sh
uv run slsk-search queries.txt
uv run slsk-search queries.txt --formats flac,mp3 --free-slots-only -o out/run1
cat queries.txt | uv run slsk-search -
```

Each search collects results for `--window` seconds (15 by default), with `--concurrency` searches in flight at once (3 by default). When it finishes it writes `results.json` and `results.csv`, or files named after your `-o` prefix. Press Ctrl-C at any point and it still saves the searches that have finished.

| Option | Default | Effect |
| --- | --- | --- |
| `--formats flac,mp3` | any | Only keep these extensions, ranked in the order given |
| `--min-bitrate 256` | 0 | Drop files reporting a lower bitrate. Files that report no bitrate (often lossless) are kept |
| `--free-slots-only` | off | Only keep users with a free upload slot right now |
| `--limit 10` | 10 | Matches kept per search |
| `--window 15` | 15 | Seconds to collect results per search |
| `--concurrency 3` | 3 | Searches in flight at once |
| `--port 60000` | 60000 | Listening port (the obfuscated port is this plus one) |
| `--no-upnp` | off | Don't ask the router to forward the listening port |

Results within each search are ranked by:

1. Users with a free upload slot first
2. Your `--formats` order, if given
3. Lossless before lossy
4. Higher bitrate
5. Shorter queue
6. Faster upload speed

## Notes

- Peers do the matching on their side, so the query terms have to appear somewhere in the file's path. Terms with no letters or digits, such as the `-` in `Artist - Title`, are dropped before sending, because a leading `-` means "exclude" on Soulseek.
- Searches reach peers through the server and the distributed network. Most results arrive within 5 to 10 seconds. A longer `--window` picks up stragglers.
- Don't fire off hundreds of searches with high concurrency. The server can throttle or temporarily ban accounts that search too often.

## Development

```sh
uv run pytest
uv run ruff check . && uv run ruff format .
```
