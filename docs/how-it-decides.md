# How it decides

The detail behind the summary in the [README](../README.md#how-it-decides). Each rule has tests under `tests/`.

## Matching

A folder only counts if the title appears as one unbroken run of words in the folder's own name (`EP`, `LP` and `and` are optional on both sides, so `&` and `and` read the same) and the artist appears in its path. Dotted initials are joined, so `X.Q.` reads as `xq` and `T.V.R.N.` as `tvrn`, and accents are ignored, so `Zoë` matches `zoe`.

Every stored candidate is checked again just before it's downloaded, and downloads in progress are checked as they run, so a tightened rule also applies to folders found earlier.

### Short or common names

Short names are held to more:

- a title made only of numbers, Roman numerals or one- and two-letter words, like `#7`, `005` or `II`, must start the folder name with the artist and end that part of the name (`.k - #7`, `[2014] .k - #7`, `[LMN012] Hollin - 333`, `.k - 2014 - #7`, `.k - #7 (2014)`) or be the whole folder name (`.k\#7`), so `K 7 Life` doesn't count
- an artist of one- or two-letter words, like `.k`, `uZ` or `Q/T/X`, must start the folder name with the title, with only a year or other tags between them (`uZ - 2015 - Reed - Glass`), or be the parent folder's whole name, with or without separators (`(.K)\Paper Lantern`, `QTX\Cold Harbour`)
- a one-word artist, like `Sample`, must be in the folder's own name or its parent, or be the whole name of a folder further up (`Haloform\Albums\Lantern`), so `Low Sample Rate (mp3 usually)\…\Kit Arlo\Drift and Fall Asleep` doesn't count for `Sample - Drift`. In the folder's own name it must start a name rather than end one, so `Remi_Sample-Drift_Mode` doesn't count either; catalogue numbers and credits before it are fine (`KR03 Sample - Drift`, `Odd Ray feat. Sample`). It mustn't run on into a longer name either, so `Marlo Vance & His Orchestra - Songs For A Night Garden` doesn't count for `Marlo. - Night Garden EP`; a comma, `&`, a credit, a tag, `DJ` or the title can follow it (`Sample, Odd Ray`, `Sample DJ`, `Marlo Night Garden EP`)
- an artist of several words must be named outside the title, unless the title itself names them (`Inside The Velvet Lamps` by The Velvet Lamps) or the path has their whole name in one run, so `DJ Ash - The Ember Glow EP` doesn't count for DJ Ember's `Ember Glow EP`; a leading `The` may be missing (`Lanterns - Paper Moon` for The Lanterns)
- a self-titled release, like `Marisol - Marisol`, needs the artist and title together in the folder name (`Marisol - Marisol`), or the title alone inside a folder named after the artist (`Marisol\Marisol`), or the artist opening the folder name with the catalogue number in the path (`Marisol-Lighthouse-(MR_007)` for catalogue number MR007), so neither `Marisol - II` nor an artist's catch-all folder like `media\Marisol` counts

### Sequels, versions and other records

- `[…]` and `{…}` tags after the folder's main name, such as `{Hollow Pine HPCD001}` or `[FLAC]`, are ignored when looking for the title, so a label's name can't stand in for it. Tags at the start, like `[2014]`, still count.
- a folder of remixes (`Remix`, `Remixes`, `RMX`, `Revisited`), a live recording (`Live`, `Alive`) or a bundle (`Bundle`, `Discography`) or a pack of parts (`Parts`, `Stems`, `Loops`) or a DJ pool edit (`Clean`, `Dirty`, `Intro`, `Outro`, `Acapella`) only counts when the title mentions it too, a title straight after `aka` is an alias rather than the title, and `More` just before the title marks a sequel, so `Songs For Rooms` doesn't take `More Songs for Rooms`
- a one-word title must open one of the folder name's parts (split at dashes and brackets), after any numbers, the artist's name or a leading `The`, so `Echo` doesn't take `Hear The Echo`.
- `The` and one word are held to the same: `The Tide` can't follow another word in its part of the name, so `On the Tide Again` doesn't count.
- a title that's just the start of the artist's name, like `Nora` by Nora Vell, has to appear after the artist's full name, so `Nora Vell - Nora Vell Sings` doesn't count.
- a title that starts with the artist's name, like `Kestrel #2` by Kestrel, needs the artist before it or nothing but tags after it, so `Kestrel 2 - Harbour 9` (another act) doesn't count.
- a Roman numeral or a single digit from 2 to 9 straight after the title marks a sequel, so `Daytrax` doesn't take `Daytrax II` and `Velvet Jazz` doesn't take `Velvet Jazz 7`
- a short year straight after the title marks another year's version, so `Grey Tuesday` doesn't take `Grey Tuesday '95` or `Grey Tuesday ‐88`, and two digits after the title count as a year when the name also gives that full year and it isn't the release's own (`Glasswork - 1995 - Grey Tuesday 95`).
- the same goes for the tracks: a folder where any track names the title followed by another year (`Grey Tuesday 1988`, `Grey Tuesday '95`) is another year's version, unless the track also names the release's own year or the year is a remaster
- `Collection` straight after the title, or `Best Of`, `Greatest Hits`, `The Story Of` or `Sampler` anywhere, marks a compilation, so `Velvet Jazz` doesn't take `Label Sampler Velvet Jazz`
- a folder whose every file is an acapella or DJ pool edit, like a lone `07 Slow Return (Acapella Mix).mp3`, doesn't count unless the title asks for one
- a `CD2`, `Disc 3` or later disc folder on its own is only part of a set, so it doesn't count; `CD1` does
- a volume or part number in the folder name (`Vol.2`, `Pt 1`, `Part II`) must also be in the title, so `Harbour Lights EP` doesn't take `Harbour Lights Vol.2`

### Placeholder artists

For `Unknown Artist`, `Various` and `VA`:

- a placeholder artist (`Unknown Artist`, `Various`, `VA`) with a placeholder or number-only title (`Unknown`, `Untitled`, `2018`) says too little, so the folder path must also contain the catalogue number (`QW006`, `lmn 2018`); otherwise `Unknown Artist - Unknown` would take anyone's untagged `Unknown Album`
- under a placeholder artist a folder dated only before the release came out is another record, so `Various - Origins` (2022) doesn't take `Various Artists - Origins (2004)` (a year that's part of the title, as in `Class of 2021`, isn't a date); named artists are exempt, since folders often give the original year of a reissue
- under a placeholder artist the title must also stand on its own, with only numbers, tags, the label or the catalogue number around it, before or after, so `Various - Northbound EP` doesn't take `Northbound + Southbound`, `Hillside Stallions` doesn't take `Hillside Stallions - Mira` and `Various - Night Tracks` doesn't take `Lumen - Night Tracks`. The placeholder must be in the folder's own name or its parent (skipping date folders like `2017 - 08`), with `Various`, `Various Artists` and `VA` read as the same, so a `Random\various\Music\Kit Arlo\Lantern Light` sorting folder doesn't count. The label or catalogue number anywhere in the path stands in for the placeholder artist, so `Hollow Pine\Run Night Run` counts for `Unknown Artist - Run Night Run` on Hollow Pine. A scene release's group tag after the year doesn't count against it, so `VA-Summer_Rooms_Vol._4-(SRM205)-WEB-2024-GRP` is fine, and nor does the catalogue number in front, even when it shares words with the title (`[LUM-NET-01] Various - Lum-Net Class of 2021 Part 1`)

### Catalogue numbers

- a folder inside a sample library (a folder above it named `Samples`, `Sample Packs` or ending in `Loops`) is never a release, so `samples\…\dub loops\synth44\c-lmn01` doesn't count as `Various - LMN01` just because the catalogue number is in the path

- a catalogue number has to stand apart from other digits and isn't looked for inside MusicBrainz IDs, so `drift-1` isn't found in `Drift - 1995` and `AB01` isn't found in `(mbid:f4857fb9-e255-4dc6-ab01-…)`
- a title that's just the catalogue number, like `Lumen005`, also counts when the number is anywhere in the path, even as a tag (`Kit Arlo - Night Channel [LUMEN005]`), as long as the artist is there too. Under a placeholder artist the folder mustn't name another artist and title as well, so `Various - AB01` doesn't take `[AB01] Odd Ray - Break The Glass`, a different label's AB01
- a bracket at the end of the title, like `Hold The Light (2002 Rework)`, can be left out when the catalogue number is in the path (`[HPR32.32] Lumen - Hold The Light (incl. 2002 Rework)`); without it, the bracket has to be there, since it usually names a particular mix

### Credits and split releases

- a split release, like `Lumen / Kit Arlo`, only needs one of its artists in the path, as long as the title is there too
- a guest or presenter credit can be left out, so `Kit Arlo Ft Remi Vance`, `Odd Ray Presents Mr. 42` and `Lumen vs. Haloform` count as `Kit Arlo`, `Odd Ray` and `Lumen`. A partner joined by `&`, `and` or a comma can be left out too when the lead artist has at least two words and either opens the folder name or comes with the catalogue number (`nora vell - passing light` for `Nora Vell & Remi Vance`); a lead name buried in someone else's credit (`Glasswork feat. Nora Vell`) doesn't count
- a two-sided title, like `North Light / Deep Water`, also counts when every side is in the folder name in any order (`Deep Water_North Light`), or one side is and the catalogue number is in the path (`[hpr 002] … - deep water`); one side on its own could be an album, so it doesn't count

## Downloading

- **Whole folders:** only non-empty audio files are fetched, in a single format per folder. Before queuing, it asks the peer for the folder's full contents, so the whole release arrives rather than just the tracks that matched the search. Duplicate copies of a track in the same folder, such as `02 Waterfall.aif` and `02 Waterfall 1.aif`, or `01. Lantern.flac` and `Kit Arlo - Rooms - 01 - Lantern.flac`, are fetched once, keeping the largest; differently numbered tracks that share a title, like several `Untitled` tracks, are all kept. Files named after a sequel of the release, like `Songs For Rooms II - 10 - Under Glass` in a `Songs for Rooms` folder, are left out, so they don't inflate the track count either; a track that is itself called `Harbour Dub II` on `Harbour Dub` is kept.
- **Bitrate:** when a peer doesn't report a lossy file's bitrate, it's worked out from the file's size and duration, so `min_bitrate` also applies to untagged MP3, AAC and Opus files.
- **Ranking:** folders with fewer tracks than most candidates (likely partial copies) go last, then your `formats` order, then lossless or 320 kbps copies (worth waiting in a queue for), then users with a free upload slot, then more tracks, then lossless before lossy, then higher bitrate, then shorter queue, then faster speed.
- **Downloads:** up to `max_active_releases` (20) releases are in flight at once, never two from the same user. Most of them sit in a user's upload queue; they download whenever that user frees a slot, as with any Soulseek client.
- **Finished files stay finished:** some peers send a file again after it's done, which puts the transfer back in the queue. A file that has completed once, or is already on disk at its full size, still counts as finished, so the release completes instead of stalling.
- **A stuck peer can't stall everything:** queueing, re-queueing or releasing a transfer gives up after a minute and logs a warning, so one peer connection that never closes can't stop the other downloads being tracked. A search that hasn't come back a minute after its `search_window` is abandoned the same way, so the search loop moves on.
- **Stray files:** a file a peer sends again after its release has finished is saved to `~/.slsk-search/unrequested` rather than loose in the downloads folder.
- **Restarts:** unfinished files resume from where they stopped. Time the service was down doesn't count towards `start_timeout` or `stall_timeout`.
- **Sharing:** `shared_dirs` are scanned at startup. When the downloads folder is inside one, the share is rescanned after each finished release so it's offered straight away. Share only what you're allowed to redistribute.

## Searching and retrying

- **Wording:** Soulseek only returns paths that contain every word of a search, so a word a folder leaves out, like a second artist, `EP` or a remix credit in brackets, hides it. Searches for a release take turns between its full wording and a core wording: the first artist (none for `Various` or `Unknown Artist`), the first side of a two-sided title, and no brackets, `EP` or `LP`. `Kit Arlo / Remi Vance - Glow / Under The Pier` is searched as `Kit Arlo Glow` every other time. The matcher still decides what counts, so a broader search only finds more folders to check.
- **Pacing:** searches run one at a time, `search_interval` (30 s) apart. The server throttles accounts that search too often, so keep it that way. A list of 1,000 releases takes about 14 hours to search once. Releases never searched go first; everything else that's due, wanted or partial, goes in the order it came due, so a partial copy waiting for a fuller one isn't held back for as long as wanted releases keep coming due.
- **Failures:** a source that fails, doesn't send its first bytes within `start_timeout` (20 minutes), or sends less than 1 MB in `stall_timeout` (1 hour), is dropped along with its partial files and that user's other copies of the release, and the next candidate starts. When none are left, the release waits (`retry_backoff`: 1 h, 4 h, 12 h, then daily) and is searched again. That search gives failed sources another go, but a source rejected as the wrong folder stays rejected. A search that turns up only rejected folders, or the copy the release already has, counts as finding nothing, so the release waits for its next search rather than sitting in `found` with nothing to download. After `max_attempts` (8) searches it is marked `given_up`.
- **Never idle:** when no release is due, it doesn't wait. It searches the release it doesn't have yet that was searched longest ago, `given_up` ones included, as long as that was at least the first `retry_backoff` step (1 hour) ago. The pace stays at one search every `search_interval`, so it searches no faster than when everything is due, but it uses the time the backoff would leave empty, when other users with different shares may be online. `--until-done` still stops once nothing is due.
- **Partial copies:** a release that finishes with fewer tracks than most of the copies seen, or whose only copy skips track numbers (`02`, `03`, `04` with no `01`) or vinyl sides (`A2`, `B2` with no `A1` or `B1`), or a various-artists release, an EP, or any release whose one file isn't named after the title (`01 Obsolate` for *Airmetique*; numbers and words like EP, Vol and The are ignored), or a copy with an audio file too small to hold a track (under 100 KB and a twentieth of the largest, which happens when a sharer's own download broke; a CD's `HTOA` pre-gap file doesn't count), is kept, but stays on the search schedule (`retry_backoff`, up to `max_attempts` searches) looking for a copy with more tracks. A fuller copy downloads into `.upgrades` inside the downloads folder; once it's complete, the old copy is moved to a `-replaced` folder next to the downloads folder (`~/Music/Soulseek-replaced` by default) and the new one takes its place. Nothing is deleted. If the fuller copy fails, the release goes back to `done` with the copy it had. While an upgrade is downloading, the release counts as `found` or `downloading` rather than `done`. `slsk upgrade` puts finished releases on this schedule by hand.
- **Logging back in:** if the connection to the server drops and the automatic log-in afterwards fails (as it can when the Mac sleeps and the network goes away), the next search logs back in first, rather than searching for hours with nobody replying.
- **Heartbeat:** the service records that it's alive every five seconds on its own, so `status` doesn't report it as stopped while it waits on a slow peer to list a folder or queue a file.

## Record-keeping

- **Rejected folders:** when a search finds nothing usable, the folders that came back (up to 50, closest to the release first) are kept in the `rejected_folders` table with the reason each was turned down, such as `sequel`, `title not in the folder name` or `below the minimum bitrate`. Later searches update them, so the table builds up a picture of what's out there for releases that are hard to find.
- **Refusals:** every refusal from a peer is recorded with its reason, and `slsk status` sums up the last 7 days. Private messages from other users go into the activity log, since clients that block people who share nothing often say so by message.
