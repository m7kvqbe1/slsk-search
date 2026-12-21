---
name: soulseek-downloads
description: Run and supervise the slsk long-running Soulseek downloader - load a wanted list of releases, keep the service alive, triage releases that can't be found and report progress. Use when asked to find or download a list of releases from Soulseek, check how the downloads are going, or keep them going over hours or days.
---

# Soulseek downloads

`slsk` (this repo, run as `uv run slsk` from the repo root) keeps a wanted list of releases in SQLite and works through it in the background. It searches, picks the best complete folder, downloads it, moves on to the next source when one fails or stalls, and searches again with backoff when nothing usable turns up. You supervise it; you don't drive individual downloads.

Only fetch material the user is allowed to have: freely licensed or public-domain releases, or their own uploads. If a list looks like commercial releases, check with the user before adding it.

## Where things live

| What | Where |
| --- | --- |
| Config | `~/.slsk-search/config.toml` (`$SLSK_HOME` overrides the folder) |
| State | `~/.slsk-search/state.db` |
| Service log | `~/.slsk-search/logs/service.log` |
| Downloads | `downloads_dir` in the config, one folder per release |
| Password | macOS Keychain, service `slsk-search` |
| Live view for the user | `uv run slsk watch` in their own terminal |

## Commands

Every command takes `--json` except `run`, `login` and `watch`. Use JSON when you act on the output.

| Command | Does |
| --- | --- |
| `slsk status --json` | Totals, service heartbeat, downloads in flight, problem releases, recent events |
| `slsk add FILE --json` | Adds a JSON list of releases, or one `Artist - Title` per line (`-` reads stdin); duplicates are ignored |
| `slsk list --status given_up --json` | Lists releases, optionally by status (`pending`, `found`, `downloading`, `done`, `given_up`, `skipped`) |
| `slsk retry ID… --json` / `slsk retry --given-up --json` | Clears attempts and searches again straight away |
| `slsk skip ID… --json` | Stops looking for a release |
| `slsk upgrade ID… --json` / `slsk upgrade --partials --json` | Looks for a fuller copy of finished releases; the old copy is moved to `<downloads>-replaced` |
| `slsk search FILE` | One-off search report (JSON + CSV), useful for trying alternative wording |
| `slsk service install --keep-awake` / `restart` / `status` / `uninstall` | Manages the launchd agent |
| `slsk watch` | Live terminal dashboard. It's interactive and meant for the user, so don't run it yourself |

## Release lifecycle

`pending` → searched → `found` (candidate folders stored) → `downloading` → `done`.

- A failed source, one that hasn't started sending within `start_timeout` (default 20 min), or one that sends less than 1 MB in `stall_timeout` (default 1 h) is dropped and the next candidate starts. Up to `max_active_releases` (20) are in flight at once, most of them waiting in users' upload queues, so `downloading` with 0 bytes is normal.
- When no candidates are left, or none matched, the release goes back to `pending` with a backoff (1 h, 4 h, 12 h, then daily). In `status` these show as `problems` with `status: waiting`.
- It keeps searching for ever by default; with `max_attempts` above 0 it becomes `given_up` after that many searches.
- A release that finishes with fewer tracks than most copies seen stays `done` but keeps being searched for a fuller copy (`totals.upgrading` in the status). While a fuller copy downloads, the release shows as `found`/`downloading`, so `done` can dip briefly; a failed upgrade returns it to `done`.
- A folder only matches when the title appears unbroken in the folder's own name and the artist in its path (short titles like `#7` and one-letter artists like `.k` must sit right next to each other; see `docs/how-it-decides.md`). Stray words in the title, like "(Remastered)" or label names, are the usual reason a release is never found. `EP` and `LP` don't matter.
- If a finished release turns out to be the wrong record, stop the service, tell the user, and don't delete anything in their music folder without asking.

## Starting a run

1. `slsk status --json`. If the config or login is missing, ask the user to run `! uv run slsk init` and `! uv run slsk login`. Never ask for the password in chat.
2. Lists usually come as a JSON array of `{"artist", "title", "year", "label", "catno"}` objects; `slsk add` takes that file as it is. Plain text also works, one `Artist - Title` per line, with catalogue numbers, years and format tags left out of the line.
3. `slsk add list.json --json` and report how many were added. If `invalid` isn't empty, tell the user which items were skipped and why.
4. If `service.running` is false, ask before installing the launchd agent (`slsk service install --keep-awake`). It survives logouts and reboots; `--keep-awake` stops the Mac idle-sleeping, on battery too (closing the lid still sleeps it). For a short supervised session, `slsk run` in a background shell works too.

## Supervising (every ~30 minutes on a /loop)

1. `slsk status --json`.
2. **Service down** (`service.running` false or `heartbeat_at` over 2 minutes old): `slsk service status --json`, read the last 50 lines of `service.log`, then `slsk service restart`. A login failure needs the user: say so and stop.
3. **Given up**: retries already take turns between the full wording and a core wording (first artist, first side, no brackets or `EP`), so only try wordings beyond that. For each, try a cleaner wording with `slsk search` on a one-line file. If a variant finds folders, `slsk skip` the old id and `slsk add` the new line. If nothing turns up, leave it and list it in your report.
4. **Waiting**: leave alone. The backoff is deliberate; hammering searches gets accounts throttled. To see why a release keeps coming up empty, query the `rejected_folders` table in `state.db` for its `release_id`: each row is a folder a search returned and the reason it was turned down.
5. **Refusals and messages**: `refusals` in the status sums up why peers refused us over the last 7 days, and `message` events are private messages from other users. If refusals mentioning sharing, leeching or bans keep growing, or users message about it, tell the user. Never add folders to `shared_dirs` yourself; only the user can decide what is safe to redistribute.
6. **Stuck downloads** are handled by the service. Only step in if the same release has been `downloading` with `idle_minutes` over 180 and the service is running; then check the log for that release.
7. Report (below).

Don't raise `max_active_releases`, shorten `search_interval` or add shared folders without asking.

## Reporting to the user

Report in the conversation, in a few lines: done/total, downloading now, newly finished since the last report, and anything that needs them (given-up releases you couldn't fix, a service that won't start, a login failure, a rise in refusals or messages about sharing). Remind them that `uv run slsk watch` shows it live. Send a push notification only when something needs them, or when the whole list is finished.
