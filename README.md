# slsk-search

A long-running Soulseek downloader for a wanted list of releases. You give it a JSON list (or `Artist - Title` lines). It searches for each one, picks the best complete folder, downloads it into a folder per release, moves on to another source when one fails or stalls, and searches again later for anything it couldn't find. It's built on [aioslsk](https://github.com/JurgenR/aioslsk), a Python implementation of the reverse-engineered Soulseek protocol.

Use it for material you're allowed to have: freely licensed releases, public-domain recordings or your own uploads.

## Setup

```sh
uv sync
uv run slsk init      # creates ~/.slsk-search/config.toml
uv run slsk login     # checks your credentials and saves the password to the Keychain
```

If the username doesn't exist yet, Soulseek registers it on your first login. Edit `~/.slsk-search/config.toml` to set the downloads folder (`~/Music/Soulseek` by default), preferred formats, shared folders and pacing. Set `SLSK_HOME` to keep everything somewhere else.

![slsk watch showing downloads in progress, releases that need attention and the activity log](docs/watch.gif)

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

### One-off searches

`slsk search FILE` searches each line once and writes ranked file matches to `results.json` and `results.csv` without downloading anything. Add `--download` to put the lines on the wanted list and run until they're done.

## Release lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: slsk add
    pending --> found: search finds matching folders
    pending --> pending: nothing matched, wait 1 h, 4 h, 12 h, then daily
    pending --> given_up: 8 searches without a match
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

- **Matching:** a folder counts only if the title appears unbroken in the folder's own name and the artist in its path. Short titles, one-word artists, placeholder artists like `Various`, sequels, remixes, other years' versions and compilations are held to stricter rules.
- **Whole folders:** it fetches the folder's full contents, in one format, skipping duplicates. `min_bitrate` applies even when the bitrate isn't reported.
- **Ranking:** fuller copies first, then your `formats` order, lossless or 320 kbps, a free upload slot, more tracks, higher bitrate, a shorter queue, then speed.
- **Downloads:** up to `max_active_releases` (20) at once, never two from the same user.
- **Failures:** a source that doesn't start within 20 minutes or sends under 1 MB an hour is dropped for the next one. With none left, the release is searched again after 1 h, 4 h, 12 h, then daily, and after 8 searches it's marked `given_up`.
- **Never idle:** when no search is due, it searches whichever release it doesn't have yet, given-up ones included, was searched longest ago, but none more than once an hour, since who's online changes through the day.
- **Partial copies** are kept while it keeps looking for a fuller one. The old copy is moved aside, never deleted.
- **Searches** alternate between the full wording and a shorter core wording, 30 s apart.

The full rules, with examples, are in [docs/how-it-decides.md](docs/how-it-decides.md).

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
