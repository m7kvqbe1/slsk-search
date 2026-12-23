# slsk-search

[![CI](https://github.com/m7kvqbe1/slsk-search/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/m7kvqbe1/slsk-search/actions/workflows/ci.yml)
[![Conventional commits](https://github.com/m7kvqbe1/slsk-search/actions/workflows/check-conventional-commits.yml/badge.svg?branch=main)](https://github.com/m7kvqbe1/slsk-search/actions/workflows/check-conventional-commits.yml)
[![Release](https://img.shields.io/github/v/release/m7kvqbe1/slsk-search)](https://github.com/m7kvqbe1/slsk-search/releases/latest)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](pyproject.toml)
[![Licence: GPL-3.0-or-later](https://img.shields.io/github/license/m7kvqbe1/slsk-search)](LICENSE)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)

A long-running Soulseek downloader for a wanted list of releases. You give it a JSON list (or `Artist - Title` lines). It searches for each one, picks the best complete folder, downloads it into a folder per release, moves on to another source when one fails or stalls, and searches again later for anything it couldn't find. It's built on [aioslsk](https://github.com/JurgenR/aioslsk), a Python implementation of the reverse-engineered Soulseek protocol.

Use it for material you're allowed to have: freely licensed releases, public-domain recordings or your own uploads.

Soulseek only works because people share. Out of the box this shares nothing, so set `shared_dirs` to folders you're allowed to redistribute. Many users won't upload to someone who shares nothing, some ban them, and a tool that only takes gives the network a reason to turn against tools like it. If the downloads folder is inside a shared folder, each finished release is shared as soon as it arrives.

![slsk watch showing downloads in progress, releases that need attention and the activity log](docs/watch.gif)

## Setup

You need Python 3.12 or later and [uv](https://docs.astral.sh/uv/). Everything runs on any platform except `slsk login`, which saves the password to the macOS Keychain, and `slsk service`, which uses launchd, so in practice it's a Mac tool.

```sh
uv sync
uv run slsk init      # creates ~/.slsk-search/config.toml
uv run slsk login     # checks your credentials and saves the password to the Keychain
```

If the username doesn't exist yet, Soulseek registers it on your first login. Edit `~/.slsk-search/config.toml` to set the downloads folder (`~/Music/Soulseek` by default), preferred formats, shared folders and pacing. Set `SLSK_HOME` to keep everything somewhere else.

### Configuration

`~/.slsk-search/config.toml` explains each setting in a comment. The ones you're most likely to change:

| Setting | Default | What it does |
| --- | --- | --- |
| `downloads_dir` | `~/Music/Soulseek` | where finished releases go |
| `formats` | any audio | allowed formats in order of preference, such as `["flac", "mp3"]` |
| `min_bitrate` | `0` (off) | skips folders below this average bitrate, even when a folder doesn't report one |
| `shared_dirs` | none | folders shared back to the network; many users won't upload to people who share nothing |
| `max_active_releases` | `20` | releases in flight at once, never two from the same user |
| `start_timeout`, `queued_timeout`, `stall_timeout` | 20 min, 6 h, 1 h | how long a source gets to start, to start once it has queued the request, and to send each 1 MB, before the next one is tried |
| `retry_backoff`, `max_attempts` | 1 h, 4 h, 12 h, daily; 0 | the wait between searches for a release with no source, and searches before it's `given_up` (0 never gives up) |
| `search_window`, `search_interval` | 20 s, 30 s | how long each search collects replies, and the gap between searches; searching faster gets the account throttled |
| `listen_port`, `upnp` | `60000`, on | the port peers connect to (and the next one up), opened on the router by UPnP |

## Usage

```sh
uv run slsk add wanted.json          # a JSON list of releases (below)
uv run slsk add eps.txt              # or one "Artist - Title" per line; # comments and blank lines are ignored
uv run slsk run                      # foreground; Ctrl-C stops it, and it resumes where it left off
uv run slsk run --until-done         # exit once nothing is due or in flight
uv run slsk status                   # progress summary (--json for agents)
uv run slsk watch                    # live dashboard in the terminal
uv run slsk list --status given_up   # releases in a state (repeat --status for several)
uv run slsk retry --given-up         # search again for everything that was given up
uv run slsk retry 12 15              # or these waiting, given-up or skipped releases, now
uv run slsk skip 12 15               # stop looking for these releases
uv run slsk upgrade --partials       # look for fuller copies of releases that came in partial (or give ids)
```

A JSON list looks like this. `artist` and `title` are required; `year`, `label` and `catno` are optional and kept with the release:

```json
[{"artist": "Example Artist", "title": "Example EP", "year": 2020, "label": "Example Records", "catno": "EXR 001"}]
```

Discogs conventions are cleaned up: a `(2)` suffix or trailing `*` on the artist is dropped, and `catno: "none"` or `year: 0` count as missing. Invalid items, including ones with nothing searchable (such as `##### - #####`), are listed by position and skipped; the rest are still added. Releases already on the list are ignored, so re-adding an updated file is safe.

To keep it going across logouts and reboots:

```sh
uv run slsk service install --keep-awake   # launchd agent; --keep-awake stops the Mac idle-sleeping, on battery too (closing the lid still sleeps it)
uv run slsk service status
uv run slsk service restart                # e.g. after pulling new code
uv run slsk service uninstall              # stops it; shutting down cleanly takes a few seconds
```

The agent runs at normal priority: as a background process macOS starved it of CPU on battery power. After pulling a change to the agent itself, run `uninstall` then `install` so launchd picks up the new settings.

Logs go to `~/.slsk-search/logs/`. `service.log` holds the downloader's own activity and any errors, rotated at 10 MB with 5 kept (about two months at a typical 1 MB a day). aioslsk's routine warnings about peers it can't reach are left out; run `slsk run -v` in the foreground to see everything. `launchd.log` only gets crashes, since errors are already in `service.log` and it isn't rotated.

### What goes where

- **`~/Music/Soulseek/Artist - Title/`**: each release gets its own folder, named as on the wanted list, with characters a filesystem can't take replaced by `_`. It holds the source folder's files in one flat folder, under their own names.
- **`~/Music/Soulseek/.upgrades/`**: a fuller copy of a partial release downloads here first, so the copy you have stays playable until the new one is complete.
- **`~/Music/Soulseek-replaced/`**: the copy a fuller one replaced. A name already there gets a number, such as `Artist - Title (2)`. Nothing in the music folder is ever deleted; clear these out yourself when you're happy.
- **`~/.slsk-search/`** (or `SLSK_HOME`): `config.toml`, the `state.db` database with the wanted list and everything it has tried, `logs/`, and `unrequested/` for files other users push to you without being asked.

### One-off searches

`slsk search FILE` searches each line once and writes ranked file matches to `results.json` and `results.csv` without downloading anything. Add `--download` to put the lines on the wanted list and run until they're done.

## Release lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: slsk add
    pending --> found: search finds matching folders
    pending --> pending: nothing matched, wait 1 h, 4 h, 12 h, then daily
    pending --> given_up: max_attempts searches without a match, if set
    given_up --> found: a search while nothing else is due finds a match
    found --> downloading: a slot is free
    downloading --> found: source fails or stalls, next candidate
    downloading --> pending: no candidates left
    downloading --> done: every file arrived
    done --> found: partial copy, fuller one found
    found --> done: no fuller copy arrived, old one kept
    given_up --> pending: slsk retry
    pending --> skipped: slsk skip
    skipped --> pending: slsk retry
```

## How it decides

- **Matching:** a folder counts only if the title appears unbroken in the folder's own name and the artist in its path. Short titles, one-word artists, placeholder artists like `Various`, sequels, remixes, other years' versions and compilations are held to stricter rules, and a folder naming another of the label's catalogue numbers is another record.
- **Whole folders:** it fetches the folder's full contents, in one format, skipping duplicates. `min_bitrate` applies even when the bitrate isn't reported.
- **Ranking:** fuller copies first, then your `formats` order, lossless or 320 kbps, a free upload slot, more tracks, higher bitrate, a shorter queue, then speed.
- **Downloads:** up to `max_active_releases` (20) at once, never two from the same user.
- **Failures:** a source that doesn't start within 20 minutes (6 hours once it has put the request in its upload queue) or sends under 1 MB an hour is dropped for the next one. With none left, the release is searched again after 1 h, 4 h, 12 h, then daily, for as long as it takes. Setting `max_attempts` marks it `given_up` after that many searches instead.
- **Never idle:** when no search is due, it searches whichever release it doesn't have yet, given-up ones included, was searched longest ago, but none more than once an hour, since who's online changes through the day. These extra searches don't count toward `max_attempts`.
- **Partial copies** are kept while it keeps looking for a fuller one. The old copy is moved aside, never deleted.
- **Searches** take turns between the full wording, a shorter core wording and the catalogue number, 30 s apart. Releases never searched go first; everything else that's due, partial copies included, goes in the order it came due.

The full rules, with examples, are in [docs/how-it-decides.md](docs/how-it-decides.md).

## Refusals and messages

Soulseek users run their own rules, and some of what you'll see looks worse than it is:

- **`Too many files` or `Too many megabytes`**: that user's queue for you is full. It's normal for popular sharers; it moves on to the next source, and tries them again at the next search.
- **`Cancelled`, `File not shared.`, `File read error.`**: the file went away or their client gave up. It moves on.
- **`Banned`, or refusals about sharing or leeching**: usually the user wants something shared back. If these keep growing, `shared_dirs` is the fix, but only share what you're allowed to redistribute.
- **`Verification required`, and messages asking you to type a word to prove you're human**: bot checks run by some users. It answers them with the word they ask for, once per user each run, and searches again for releases that user turned down, so the download gets another go. It doesn't reply to any other message.

Refusals over the last 7 days appear in `slsk status` and the dashboard; private messages appear in the activity log.

## Watching it run

```sh
uv run slsk watch
```

A live dashboard in the terminal, refreshed every 2 seconds:
- the service state, overall progress and releases finished per day
- what's downloading now
- tabs for releases that need attention, recently finished releases, refusals from peers and the activity log

Keys 1–4 switch tabs, `r` refreshes and `q` quits. It only reads the database, so you can open and close it while the service runs.

The recording at the top uses made-up releases and users. To make it again, run `vhs docs/demo/watch.tape` ([VHS](https://github.com/charmbracelet/vhs)); `docs/demo/seed.py` fills a throwaway home with demo data and keeps the downloads moving while it records.

## Agents

`.claude/skills/soulseek-downloads/SKILL.md` is the playbook for an agent supervising a long run: loading lists, keeping the service alive, triaging releases it can't find and reporting progress.

## Development

```sh
git config core.hooksPath .githooks   # once per clone: check commit messages before they're made
uv run pytest
uv run ruff check . && uv run ruff format .
```

Commits follow [Conventional Commits](https://www.conventionalcommits.org/) (`fix: …`, `feat: …`, `docs: …`). CI runs the linters and tests on every push and pull request, checks new commit messages with [commitlint](https://commitlint.js.org/) (the `commit-msg` hook in `.githooks` runs the same check locally, and needs `npx`), and fails while `fixup!`, `squash!` or `amend!` commits are waiting to be squashed. When main passes, [python-semantic-release](https://python-semantic-release.readthedocs.io/) works out the next version from the commits since the last tag: `fix` bumps the patch version and `feat` the minor version (major stays at 0 until 1.0.0). It updates `pyproject.toml`, `uv.lock` and `CHANGELOG.md`, tags the release and publishes it on GitHub with the built package attached. Other types, such as `docs`, `test` or `ci`, don't make a release.

## Licence

GPL-3.0-or-later, the same as [aioslsk](https://github.com/JurgenR/aioslsk), which it builds on. See [LICENSE](LICENSE).
