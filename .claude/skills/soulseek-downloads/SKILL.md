---
name: soulseek-downloads
description: Run and supervise the slsk long-running Soulseek downloader - load a wanted list of releases, keep the service alive, triage releases that can't be found, refresh the live dashboard and report progress. Use when asked to find or download a list of releases from Soulseek, check how the downloads are going, or keep them going over hours or days.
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
| Dashboard | https://claude.ai/artifact/7QZS54qo24U3ZJ1Ug7onhX |

## Commands

Every command takes `--json` except `run`, `login` and `dashboard-data`. Use JSON when you act on the output.

| Command | Does |
| --- | --- |
| `slsk status --json` | Totals, service heartbeat, downloads in flight, problem releases, recent events |
| `slsk add FILE --json` | Adds one `Artist - Title` release per line (`-` reads stdin); duplicates are ignored |
| `slsk list --status given_up --json` | Lists releases, optionally by status (`pending`, `found`, `downloading`, `done`, `given_up`, `skipped`) |
| `slsk retry ID… --json` / `slsk retry --given-up --json` | Clears attempts and searches again straight away |
| `slsk skip ID… --json` | Stops looking for a release |
| `slsk search FILE` | One-off search report (JSON + CSV), useful for trying alternative wording |
| `slsk service install --keep-awake` / `restart` / `status` / `uninstall` | Manages the launchd agent |
| `slsk dashboard-data -o PATH` | Writes the dashboard snapshot |

## Release lifecycle

`pending` → searched → `found` (candidate folders stored) → `downloading` → `done`.

- A failed or stalled source (`stall_timeout`, default 1 h with no bytes) is dropped and the next candidate starts.
- When no candidates are left, or none matched, the release goes back to `pending` with a backoff (1 h, 4 h, 12 h, then daily). In `status` these show as `problems` with `status: waiting`.
- After `max_attempts` searches (default 8) it becomes `given_up`.
- A folder only matches when every word of the line appears in its path, so stray words ("EP", "(Remastered)", label names) are the usual reason a release is never found.

## Starting a run

1. `slsk status --json`. If the config or login is missing, ask the user to run `! uv run slsk init` and `! uv run slsk login`. Never ask for the password in chat.
2. Lists usually come as a JSON array of `{"artist", "title", "year", "label", "catno"}` objects; `slsk add` takes that file as it is. Plain text also works, one `Artist - Title` per line, with catalogue numbers, years and format tags left out of the line.
3. `slsk add list.json --json` and report how many were added. If `invalid` isn't empty, tell the user which items were skipped and why.
4. If `service.running` is false, ask before installing the launchd agent (`slsk service install --keep-awake`). It survives logouts and reboots; `--keep-awake` stops the Mac sleeping on mains power. For a short supervised session, `slsk run` in a background shell works too.

## Supervising (every ~30 minutes on a /loop)

1. `slsk status --json`.
2. **Service down** (`service.running` false or `heartbeat_at` over 2 minutes old): `slsk service status --json`, read the last 50 lines of `service.log`, then `slsk service restart`. A login failure needs the user: say so and stop.
3. **Given up**: for each, try a cleaner wording with `slsk search` on a one-line file. If a variant finds folders, `slsk skip` the old id and `slsk add` the new line. If nothing turns up, leave it and list it in your report.
4. **Waiting**: leave alone. The backoff is deliberate; hammering searches gets accounts throttled.
5. **Refusals and messages**: `refusals` in the status sums up why peers refused us over the last 7 days, and `message` events are private messages from other users. If refusals mentioning sharing, leeching or bans keep growing, or users message about it, tell the user. Never add folders to `shared_dirs` yourself; only the user can decide what is safe to redistribute.
6. **Stuck downloads** are handled by the service. Only step in if the same release has been `downloading` with `idle_minutes` over 180 and the service is running; then check the log for that release.
7. Refresh the dashboard (below).
8. Report (below).

Don't raise `max_active_releases`, shorten `search_interval` or add shared folders without asking.

## Refreshing the dashboard

The dashboard is an Artifact of the Data type. Seven datasets (`totals`, `active`, `problems`, `recent`, `daily`, `events`, `refusals`) all read one uploaded `snapshot.json`; each picks its own section with a loader in the page.

1. `uv run slsk dashboard-data -o <scratchpad>/snapshot.json`
2. Upload it: Artifact `publish` with `url` = the dashboard, `file_path` = that file, `asset: true`. Note the returned `/_blob/<id>`.
3. `ArtifactData` `list` on collection `datasets` to get each document's `version` and current `source.url`.
4. One `ArtifactData` `batch` of seven `update` writes, each pinned with `if_version`, setting `source.url` to the new blob and `updated` to `{"at": "<now, ISO with Z>", "by": "slsk dashboard-data"}`.
5. Delete the previous blob (Artifact `delete` with `url` and `path` = its 32-character id) once nothing points at it.

The page source is `dashboard/index.html` in this repo. Change it there and write it to `files/index.html` in the store, rather than editing the store copy by hand.

## Reporting to the user

Keep it to a few lines: done/total, downloading now, newly finished since the last report, anything that needs them (given-up releases you couldn't fix, a service that won't start, a login failure, a rise in refusals or messages about sharing), and the dashboard link. Send a push notification only when something needs them, or when the whole list is finished.
