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
uv run slsk add wanted.json      # a JSON list of releases (below)
uv run slsk add eps.txt          # or one "Artist - Title" per line; # comments and blank lines are ignored
uv run slsk run                  # foreground; Ctrl-C stops it, and it resumes where it left off
uv run slsk status               # progress summary (--json for agents)
uv run slsk watch                # live dashboard in the terminal
uv run slsk list --status given_up
uv run slsk retry --given-up     # search again for everything that was given up
uv run slsk skip 12 15           # stop looking for these releases
uv run slsk upgrade --partials   # look for fuller copies of releases that came in partial (or give ids)
```

A JSON list looks like this. `artist` and `title` are required; `year`, `label` and `catno` are optional and kept with the release:

```json
[{"artist": ".g", "title": "Chicken Coma", "year": 2012, "label": "Real Tone Records", "catno": "RTR 061"}]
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

Logs go to `~/.slsk-search/logs/`. `service.log` holds the downloader's own activity and any errors, rotated at 10 MB with 5 kept (about 10 days). aioslsk's routine warnings about peers it can't reach are left out; run `slsk run -v` in the foreground to see everything. `launchd.log` only gets crashes, since errors are already in `service.log` and it isn't rotated.

### One-off searches

`slsk search FILE` searches each line once and writes ranked file matches to `results.json` and `results.csv` without downloading anything. Add `--download` to put the lines on the wanted list and run until they're done.

## Release lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: slsk add
    pending --> found: search finds matching folders
    pending --> pending: nothing matched, wait 1 h, 4 h, 12 h, then daily
    pending --> given_up: 8 searches without a match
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

- **Matching:** a folder only counts if the title appears as one unbroken run of words in the folder's own name (`EP`, `LP` and `and` are optional on both sides, so `&` and `and` read the same) and the artist appears in its path. Dotted initials are joined, so `B.G.` reads as `bg` and `F.T.N.W.O.` as `ftnwo`, and accents are ignored, so `Agnès` matches `agnes`. Short names are held to more:
  - a title made only of numbers, Roman numerals or one- and two-letter words, like `#4`, `005` or `II`, must start the folder name with the artist and end that part of the name (`.g - #4`, `[2014] .g - #4`, `[FE076] Tunik - 777`, `.g - 2014 - #4`, `.g - #4 (2014)`) or be the whole folder name (`.g\#4`), so `G 4 Life` doesn't count
  - an artist of one- or two-letter words, like `.g`, `iO` or `O/V/R`, must start the folder name with the title, with only a year or other tags between them (`iO - 2015 - Flute - Creeps`), or be the parent folder's whole name, with or without separators (`(.G)\Chicken Coma`, `OVR\Post-Traumatic Son`)
  - a one-word artist, like `Format`, must be in the folder's own name or its parent, or be the whole name of a folder further up (`Orbital\Albums\Belfast`), so `Lossy Format (mp3 usually)\…\Yung Bae\Dance and Fall in Love` doesn't count for `Format - Dance`. In the folder's own name it must start a name rather than end one, so `Mikie_Format-Dance_Device` doesn't count either; catalogue numbers and credits before it are fine (`SV06 Substance - Relish`, `Mad Mike feat. Davina`). It mustn't run on into a longer name either, so `Bobby Christian & His Orchestra - Strings For A Space Age` doesn't count for `Bobby. - Space Age EP`; a comma, `&`, a credit, a tag, `DJ` or the title can follow it (`Dubstar, C-Rock`, `Samo DJ`, `Bobby Space Age EP`)
  - an artist of several words must be named outside the title, unless the title itself names them (`Bizarre Ride II The Pharcyde`) or the path has their whole name in one run, so `DJ SS - The Sound of The Future Sneak Preview EP` doesn't count for DJ Sneak's `Sneak Preview EP`; a leading `The` may be missing (`Cult - The Mail Must Go Through`)
  - a self-titled release, like `Andrés - Andrés`, needs the artist and title together in the folder name (`Andrés - Andrés`), or the title alone inside a folder named after the artist (`Andrés\Andrés`), or the artist opening the folder name with the catalogue number in the path (`Trybet-Belong-(DR_003)` for `Trybet - Trybet`, DR003), so neither `Andrés - II` nor an artist's catch-all folder like `media\Gesloten Cirkel` counts
  - `[…]` and `{…}` tags after the folder's main name, such as `{Art of Vengeance AOVCD001}` or `[FLAC]`, are ignored when looking for the title, so a label's name can't stand in for it. Tags at the start, like `[2014]`, still count.
  - a folder of remixes (`Remix`, `Remixes`, `RMX`, `Revisited`), a live recording (`Live`, `Alive`) or a bundle (`Bundle`, `Discography`) or a pack of parts (`Parts`, `Stems`, `Loops`) or a DJ pool edit (`Clean`, `Dirty`, `Intro`, `Outro`, `Acapella`) only counts when the title mentions it too, a title straight after `aka` is an alias rather than the title, and `More` just before the title marks a sequel, so `Music For Films` doesn't take `More Music for Films`
  - a one-word title must open one of the folder name's parts (split at dashes and brackets), after any numbers, the artist's name or a leading `The`, so `Girl` doesn't take `You Go Girl`. The same goes for `The` and one word: `The Raw` can't follow another word in its part of the name, so `On the Raw Again` doesn't count. A title that's just the start of the artist's name, like `Letta` by Letta Mbulu, has to appear after the artist's full name, so `Letta Mbulu - Letta Mbulu Sings` doesn't count. A title that starts with the artist's name, like `Objekt #4` by Objekt, needs the artist before it or nothing but tags after it, so `Objekt 4 - Facility 77` (another act) doesn't count. A Roman numeral or a single digit from 2 to 9 straight after the title marks a sequel, so `Lifetrax` doesn't take `Lifetrax II` and `Mushroom Jazz` doesn't take `Mushroom Jazz 7`; a short year straight after the title marks another year's version, so `Blue Monday` doesn't take `Blue Monday '95` or `Blue Monday ‐88`, and two digits after the title count as a year when the name also gives that full year and it isn't the release's own (`New Order - 1995 - Blue Monday 95`). The same goes for the tracks: a folder where any track names the title followed by another year (`Blue Monday 1988`, `Blue Monday '95`) is another year's version, unless the track also names the release's own year or the year is a remaster; `Collection` straight after the title, or `Best Of`, `Greatest Hits`, `The Story Of` or `Sampler` anywhere, marks a compilation, so `Mushroom Jazz` doesn't take `Tribe Sampler Mushroom Jazz`
  - a placeholder artist (`Unknown Artist`, `Various`, `VA`) with a placeholder or number-only title (`Unknown`, `Untitled`, `2018`) says too little, so the folder path must also contain the catalogue number (`YW006`, `glg 2018`); otherwise `Unknown Artist - Unknown` would take anyone's untagged `Unknown Album`
  - under a placeholder artist a folder dated only before the release came out is another record, so `Various - Genesis` (2022) doesn't take `Various Artists - Genesis (2004)` (a year that's part of the title, as in `Class of 2021`, isn't a date); named artists are exempt, since folders often give the original year of a reissue
  - under a placeholder artist the title must also stand on its own, with only numbers, tags, the label or the catalogue number around it, before or after, so `Various - Forward EP` doesn't take `Forward + Rewind`, `Bosconi Stallions` doesn't take `Bosconi Stallions - Teona` and `Various - Acid Tracks` doesn't take `Phuture - Acid Tracks`. The placeholder must be in the folder's own name or its parent (skipping date folders like `2017 - 08`), with `Various`, `Various Artists` and `VA` read as the same, so a `Random\various\Music\Catz 'N Dogz\Get It Right` sorting folder doesn't count. The label or catalogue number anywhere in the path stands in for the placeholder artist, so `Moxie\Run Disco Run` counts for `Unknown Artist - Run Disco Run` on Moxie A scene release's group tag after the year doesn't count against it, so `VA-Buone_Vacanze_Vol._4-(BAP205)-WEB-2024-PTC` is fine, and nor does the catalogue number in front, even when it shares words with the title (`[NUG-NET-01] Various - Nug-Net Class of 2021 Part 1`)
  - a catalogue number has to stand apart from other digits and isn't looked for inside MusicBrainz IDs, so `inertia-1` isn't found in `Inertia - 1995` and `BD01` isn't found in `(mbid:f4857fb9-e255-4dc6-bd01-…)`
  - a title that's just the catalogue number, like `Counter005`, also counts when the number is anywhere in the path, even as a tag (`Ed Davenport - Head Channel [COUNTER005]`), as long as the artist is there too. Under a placeholder artist the folder mustn't name another artist and title as well, so `Various - BD01` doesn't take `[BD01] Global Goon - Destroy The Mirror`, a different label's BD01
  - a bracket at the end of the title, like `Just Close Your Eyes (2002 Rework)`, can be left out when the catalogue number is in the path (`[FOD32.32] Gecko - Just Close Your Eyes (incl. 2002 Rework)`); without it, the bracket has to be there, since it usually names a particular mix
  - a split release, like `Monophonics / Destruments`, only needs one of its artists in the path, as long as the title is there too
  - a guest or presenter credit can be left out, so `Tevo Howard Ft Rick Howard`, `Mike Dunn Presents Mr. 69` and `Aquasky vs. Masterblaster` count as `Tevo Howard`, `Mike Dunn` and `Aquasky`. A partner joined by `&`, `and` or a comma can be left out too when the lead artist has at least two words and either opens the folder name or comes with the catalogue number (`johnny hunter - passing through fyah` for `Johnny Hunter & Remi Mazet`); a lead name buried in someone else's credit (`Soul Element feat. Peven Everett`) doesn't count
  - a two-sided title, like `Escape To Nowhere / Breath Control`, also counts when every side is in the folder name in any order (`Breath Control_Escape To Nowhere`), or one side is and the catalogue number is in the path (`[frr 002] … - breath control`); one side on its own could be an album, so it doesn't count
  - a folder whose every file is an acapella or DJ pool edit, like a lone `07 The Way We Used To (Acapella Mix).mp3`, doesn't count unless the title asks for one
  - a `CD2`, `Disc 3` or later disc folder on its own is only part of a set, so it doesn't count; `CD1` does
  - a volume or part number in the folder name (`Vol.2`, `Pt 1`, `Part II`) must also be in the title, so `Pepper Exchange EP` doesn't take `Pepper Exchange Vol.2`
  - every stored candidate is checked again just before it's downloaded, and downloads in progress are checked as they run, so a tightened rule also applies to folders found earlier
- **Whole folders:** only non-empty audio files are fetched, in a single format per folder. Before queuing, it asks the peer for the folder's full contents, so the whole release arrives rather than just the tracks that matched the search. Duplicate copies of a track in the same folder, such as `02 Waterfall.aif` and `02 Waterfall 1.aif`, or `01. Says.flac` and `Nils Frahm - Spaces - 01 - Says.flac`, are fetched once, keeping the largest; differently numbered tracks that share a title, like several `Untitled` tracks, are all kept. Files named after a sequel of the release, like `Music For Films II - 10 - Under Stars` in a `Music for Films` folder, are left out, so they don't inflate the track count either; a track that is itself called `Quadrant Dub II` on `Quadrant Dub` is kept.
- **Bitrate:** when a peer doesn't report a lossy file's bitrate, it's worked out from the file's size and duration, so `min_bitrate` also applies to untagged MP3, AAC and Opus files.
- **Ranking:** folders with fewer tracks than most candidates (likely partial copies) go last, then your `formats` order, then lossless or 320 kbps copies (worth waiting in a queue for), then users with a free upload slot, then more tracks, then lossless before lossy, then higher bitrate, then shorter queue, then faster speed.
- **Downloads:** up to `max_active_releases` (20) releases are in flight at once, never two from the same user. Most of them sit in a user's upload queue; they download whenever that user frees a slot, as with any Soulseek client.
- **Finished files stay finished:** some peers send a file again after it's done, which puts the transfer back in the queue. A file that has completed once, or is already on disk at its full size, still counts as finished, so the release completes instead of stalling.
- **A stuck peer can't stall everything:** queueing, re-queueing or releasing a transfer gives up after a minute and logs a warning, so one peer connection that never closes can't stop the other downloads being tracked.
- **Logging back in:** if the connection to the server drops and the automatic log-in afterwards fails (as it can when the Mac sleeps and the network goes away), the next search logs back in first, rather than searching for hours with nobody replying.
- **Heartbeat:** the service records that it's alive every five seconds on its own, so `status` doesn't report it as stopped while it waits on a slow peer to list a folder or queue a file.
- **Failures:** a source that fails, doesn't send its first bytes within `start_timeout` (20 minutes), or sends less than 1 MB in `stall_timeout` (1 hour), is dropped along with its partial files and that user's other copies of the release, and the next candidate starts. When none are left, the release waits (`retry_backoff`: 1 h, 4 h, 12 h, then daily) and is searched again. That search gives failed sources another go, but a source rejected as the wrong folder stays rejected. After `max_attempts` (8) searches it is marked `given_up`.
- **Wording:** Soulseek only returns paths that contain every word of a search, so a word a folder leaves out, like a second artist, `EP` or a remix credit in brackets, hides it. Searches for a release take turns between its full wording and a core wording: the first artist (none for `Various` or `Unknown Artist`), the first side of a two-sided title, and no brackets, `EP` or `LP`. `Adam Marshall / Matt Maaskant - Vamp / Outside The Cave` is searched as `Adam Marshall Vamp` every other time. The matcher still decides what counts, so a broader search only finds more folders to check.
- **Pacing:** searches run one at a time, `search_interval` (30 s) apart. The server throttles accounts that search too often, so keep it that way. A list of 1,000 releases takes about 14 hours to search once.
- **Partial copies:** a release that finishes with fewer tracks than most of the copies seen, or whose only copy skips track numbers (`02`, `03`, `04` with no `01`), or a various-artists release that arrives as a single file, is kept, but stays on the search schedule (`retry_backoff`, up to `max_attempts` searches) looking for a copy with more tracks. A fuller copy downloads into `.upgrades` inside the downloads folder; once it's complete, the old copy is moved to a `-replaced` folder next to the downloads folder (`~/Music/Soulseek-replaced` by default) and the new one takes its place. Nothing is deleted. If the fuller copy fails, the release goes back to `done` with the copy it had. While an upgrade is downloading, the release counts as `found` or `downloading` rather than `done`. `slsk upgrade` puts finished releases on this schedule by hand.
- **Stray files:** a file a peer sends again after its release has finished is saved to `~/.slsk-search/unrequested` rather than loose in the downloads folder.
- **Restarts:** unfinished files resume from where they stopped. Time the service was down doesn't count towards `start_timeout` or `stall_timeout`.
- **Sharing:** `shared_dirs` are scanned at startup. When the downloads folder is inside one, the share is rescanned after each finished release so it's offered straight away. Share only what you're allowed to redistribute.
- **Rejected folders:** when a search finds nothing usable, the folders that came back (up to 50, closest to the release first) are kept in the `rejected_folders` table with the reason each was turned down, such as `sequel`, `title not in the folder name` or `below the minimum bitrate`. Later searches update them, so the table builds up a picture of what's out there for releases that are hard to find.
- **Refusals:** every refusal from a peer is recorded with its reason, and `slsk status` sums up the last 7 days. Private messages from other users go into the activity log, since clients that block people who share nothing often say so by message.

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
uv run pytest
uv run ruff check . && uv run ruff format .
```
