import os
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass, replace
from functools import partial
from itertools import pairwise, takewhile
from statistics import median

from aioslsk.protocol.primitives import AttributeKey, FileData
from aioslsk.search.model import SearchResult

from .matches import LOSSLESS_EXTENSIONS, file_extension, format_rank
from .releases import ReleaseSpec, tokens, words

STUB_SIZE = 100_000
AUDIO_EXTENSIONS = LOSSLESS_EXTENSIONS | {"mp3", "m4a", "aac", "ogg", "oga", "opus", "wma"}
DISC_FOLDER = re.compile(r"^(cd|disc|disk)\s*\d+$", re.IGNORECASE)
TAG = re.compile(r"\[[^\]]*\]|\{[^}]*\}")
LEADING_TAGS = re.compile(r"^(?:\s*(?:\[[^\]]*\]|\{[^}]*\}))*")
OPTIONAL_WORDS = frozenset({"ep", "lp", "and"})
SERIES_MARKERS = frozenset({"vol", "volume", "pt", "part"})
REMIX_WORDS = frozenset({"remix", "remixes", "remixed", "rmx", "rmxs", "revisited"})
LIVE_WORDS = frozenset({"live", "alive"})
COLLECTION_WORDS = frozenset({"bundle", "discography"})
FEATURE_WORDS = frozenset({"feat", "ft", "featuring"})
LATER_RECORD_GAP = 3
MOST_EP_TRACKS = 9
VIDEO_EDITING_WORDS = frozenset({"edits", "edit", "editing", "projects", "project", "clips", "footage"})
ARTIST_FOLDER_WORDS = COLLECTION_WORDS | {"collection"}
CATALOGUE_NUMBER_OVERRIDES = frozenset(
    {
        "artist not in the path",
        "title not in the folder name",
        "title not on its own under a placeholder artist",
        "short title not next to the artist",
        "title starting with the artist's name not on its own",
        "one-word title not opening a part",
        "self-titled release not named in full",
    }
)
PARTS_WORDS = frozenset({"parts", "stems", "loops"})
DJ_EDIT_WORDS = frozenset({"clean", "dirty", "intro", "outro", "acapella", "acappella"})
SEQUEL_DIGIT = re.compile(r"[2-9]")
SHORT_YEAR = re.compile(r"['‘’‐]\s?(\d{2})(?!\d)")
FULL_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
TIGHT_SHORT_YEAR = re.compile(r"['‘’‐](\d{2})(?!\d)")
REMASTER_WORDS = frozenset({"remaster", "remastered", "remasters"})
COMPILATION_PHRASES = (["best", "of"], ["greatest", "hits"], ["story", "of"])
TAG_WORDS = frozenset(
    {
        "flac",
        "mp3",
        "wav",
        "aiff",
        "web",
        "vinyl",
        "cd",
        "cdm",
        "kbps",
        "bit",
        "khz",
        "promo",
        "remastered",
        "v0",
        "slsk",
    }
)
PLACEHOLDER_ARTISTS = (["unknown", "artist"], ["various"], ["various", "artists"], ["va"])
PLACEHOLDER_TITLES = (["unknown"], ["untitled"])
VARIOUS_WORDS = frozenset({"various", "va"})
PLACEHOLDER_WORDS = frozenset({"various", "artists", "va", "unknown", "artist"})
SEQUEL_NUMERALS = frozenset({"ii", "iii", "iv", "vi", "vii", "viii", "ix"})
SEGMENT = re.compile(r"[-–—()\[\]{}+]")
NAME_SEPARATOR = re.compile(r"[-–—()\[\]{}+,;&]")
TRACK_NUMBER = re.compile(r"(\d{1,2})(?=[\s._-])")
VINYL_POSITION = re.compile(r"([a-h])(\d)(?=[\s._-])", re.IGNORECASE)
DISC_AND_TRACK = re.compile(r"\d{1,2}[-.]\d{1,2}\D")
FIRST_DISC = re.compile(r"^0?1[-.](?=\d{1,2}\D)")
IDENTIFIER = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
SCENE_GROUP = re.compile(r"-(?:19|20)\d{2}-([A-Za-z0-9_]+)$")
SIDE_SEPARATOR = re.compile(r"\s+/\s+")
GUEST_CREDIT = re.compile(r"\s+(?:feat\.?|ft\.?|featuring|presents|pres\.|vs\.?|versus|with)\s+", re.IGNORECASE)
PARTNER_CREDIT = re.compile(r"\s*,\s*|\s+(?:&|and)\s+", re.IGNORECASE)
TRAILING_BRACKET = re.compile(r"\s*\([^()]*\)\s*$")
LEADING_ARTICLES = frozenset({"the", "a"})
ROMAN_NUMERALS = {
    "i": "1",
    "ii": "2",
    "iii": "3",
    "iv": "4",
    "v": "5",
    "vi": "6",
    "vii": "7",
    "viii": "8",
    "ix": "9",
    "x": "10",
}
HIGH_BITRATE = 300
NUMBER_OR_DISC = re.compile(r"\d+|(cd|disc|disk)\d*")
TRACK_POSITION = re.compile(r"(?:\d+-)?\d+|[a-h]\d{0,2}")
COPY_MARKER = re.compile(r"\d|copy")
CUT_SHORT_COPY = re.compile(r"-\d+$")
JOINING_WORDS = frozenset({"and"})
CREDIT_WORDS = frozenset({"feat", "ft", "featuring", "pres", "presents", "vs", "x", "by", "and", "with", "aka"})


@dataclass(frozen=True, slots=True)
class FolderFile:
    remote_path: str
    size: int
    bitrate: int | None = None

    @property
    def name(self) -> str:
        return split_remote_path(self.remote_path)[1]

    @property
    def extension(self) -> str:
        return file_extension(self.remote_path)


@dataclass(frozen=True, slots=True)
class FolderCandidate:
    username: str
    folder: str
    files: tuple[FolderFile, ...]
    has_free_slots: bool
    queue_size: int
    upload_speed: int

    @property
    def tracks(self) -> int:
        return len(self.files)

    @property
    def total_bytes(self) -> int:
        return sum(file.size for file in self.files)

    @property
    def extension(self) -> str:
        return Counter(file.extension for file in self.files).most_common(1)[0][0]

    @property
    def bitrate(self) -> int | None:
        known = [file.bitrate for file in self.files if file.bitrate]
        return round(sum(known) / len(known)) if known else None


def split_remote_path(path: str) -> tuple[str, str]:
    separator = "\\" if "\\" in path else "/"
    folder, _, name = path.rpartition(separator)
    return folder, name


def is_audio(path: str) -> bool:
    return file_extension(path) in AUDIO_EXTENSIONS


def single_format(files: Iterable[FolderFile], formats: tuple[str, ...] = ()) -> list[FolderFile]:
    audio = [file for file in files if is_audio(file.remote_path) and file.size > 0]
    counts = Counter(file.extension for file in audio)

    if not counts:
        return []

    chosen = min(
        counts,
        key=lambda extension: (
            format_rank(formats, extension),
            extension not in LOSSLESS_EXTENSIONS,
            -counts[extension],
        ),
    )
    return distinct_tracks([file for file in audio if file.extension == chosen])


def track_key(file: FolderFile) -> tuple[str, tuple[str, ...]] | None:
    found = words(FIRST_DISC.sub("", file.name.rsplit(".", 1)[0], count=1))
    folder = set(words(split_remote_path(file.remote_path)[0]))
    positions = [
        index for index, word in enumerate(found) if TRACK_POSITION.fullmatch(word) and set(found[:index]) <= folder
    ]

    if not positions:
        return None

    start = positions[-1]
    rest = [word for word in found[start + 1 :] if word not in JOINING_WORDS]
    title = rest[:-1] if len(rest) > 1 and COPY_MARKER.fullmatch(rest[-1]) else rest
    return (found[start], tuple(title)) if title else None


def without_copy_markers(found: list[str]) -> list[str]:
    return without_copy_markers(found[:-1]) if len(found) > 1 and COPY_MARKER.fullmatch(found[-1]) else found


def copy_key(file: FolderFile) -> tuple[tuple[str, ...], int]:
    return tuple(without_copy_markers(words(file.name.rsplit(".", 1)[0]))), file.size


def named_copy_key(file: FolderFile) -> Hashable:
    return track_key(file) or copy_key(file)


def recording_key(file: FolderFile) -> Hashable:
    key = track_key(file)
    return (key[0], file.size) if key else file


def largest_of_each(files: list[FolderFile], key: Callable[[FolderFile], Hashable]) -> list[FolderFile]:
    copies: dict[Hashable, list[FolderFile]] = defaultdict(list)

    for file in files:
        copies[key(file)].append(file)

    kept = {max(group, key=lambda file: (file.size, -len(file.name))) for group in copies.values()}
    return [file for file in files if file in kept]


def stem(file: FolderFile) -> str:
    return file.name.rsplit(".", 1)[0]


def is_cut_short_copy(file: FolderFile, files: list[FolderFile]) -> bool:
    shortened = CUT_SHORT_COPY.sub("", stem(file))
    return shortened != stem(file) and any(
        other.size == file.size
        and not CUT_SHORT_COPY.search(stem(other))
        and stem(other).startswith(shortened)
        and stem(other) != shortened
        for other in files
    )


def without_cut_short_copies(files: list[FolderFile]) -> list[FolderFile]:
    return [file for file in files if not is_cut_short_copy(file, files)]


def distinct_tracks(files: list[FolderFile]) -> list[FolderFile]:
    return without_cut_short_copies(largest_of_each(largest_of_each(files, named_copy_key), recording_key))


def estimated_bitrate(item: FileData) -> int | None:
    attributes = item.get_attribute_map()
    duration = attributes.get(AttributeKey.DURATION)
    lossy = file_extension(item.filename) not in LOSSLESS_EXTENSIONS
    return round(item.filesize * 8 / 1000 / duration) if lossy and duration else None


def to_folder_file(item: FileData) -> FolderFile:
    return FolderFile(
        item.filename, item.filesize, item.get_attribute_map().get(AttributeKey.BITRATE) or estimated_bitrate(item)
    )


def folders_of(result: SearchResult) -> list[FolderCandidate]:
    grouped: dict[str, list[FolderFile]] = defaultdict(list)

    for item in result.shared_items:
        if is_audio(item.filename):
            grouped[split_remote_path(item.filename)[0]].append(to_folder_file(item))

    return [
        FolderCandidate(
            username=result.username,
            folder=folder,
            files=tuple(sorted(files, key=lambda file: file.remote_path)),
            has_free_slots=result.has_free_slots,
            queue_size=result.queue_size,
            upload_speed=result.avg_speed,
        )
        for folder, files in grouped.items()
    ]


def own_name(folder: str) -> str:
    parent, leaf = split_remote_path(folder)
    return f"{split_remote_path(parent)[1]} {leaf}" if DISC_FOLDER.match(leaf.strip()) else leaf


def compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def names_catalogue_number(catno: str | None, folder: str) -> bool:
    path = compact(IDENTIFIER.sub(" ", folder))
    return any(names_number(compact(number), path) for number in (catno or "").split(","))


def names_number(number: str, path: str) -> bool:
    return len(number) >= 4 and any(
        not (number[-1].isdigit() and path[end : end + 1].isdigit())
        and not (number[0].isdigit() and path[start - 1 : start].isdigit())
        for start in (match.start() for match in re.finditer(re.escape(number), path))
        for end in [start + len(number)]
    )


def is_placeholder(artist: list[str], title: list[str]) -> bool:
    return artist in PLACEHOLDER_ARTISTS and (is_weak(title) or title in PLACEHOLDER_TITLES)


def in_sample_library(folder: str) -> bool:
    parents = re.split(r"[\\/]", split_remote_path(folder)[0])
    return any(
        (words(part)[-1:] in (["samples"], ["loops"])) or words(part) in (["sample", "packs"], ["sample", "pack"])
        for part in parents
    )


def in_video_editing(folder: str) -> bool:
    return any(
        "video" in found and set(found) & VIDEO_EDITING_WORDS
        for found in (words(part) for part in re.split(r"[\\/]", split_remote_path(folder)[0]))
    )


def in_unfinished_downloads(folder: str) -> bool:
    return any(words(part) == ["downloading"] for part in re.split(r"[\\/]", split_remote_path(folder)[0]))


def is_later_disc(folder: str) -> bool:
    leaf = split_remote_path(folder)[1].strip()
    return bool(DISC_FOLDER.match(leaf)) and int(re.sub(r"\D", "", leaf)) > 1


def main_part(text: str) -> str:
    leading = LEADING_TAGS.match(text).group()
    rest = TAG.sub(" ", text[len(leading) :])
    return leading + rest if rest.strip(" -_.") else text


def is_weak(found: list[str]) -> bool:
    return all(word.isdigit() or len(word) <= 2 or word in ROMAN_NUMERALS for word in found)


def series_numbers(found: list[str]) -> set[str]:
    return {ROMAN_NUMERALS.get(number, number) for marker, number in pairwise(found) if marker in SERIES_MARKERS}


def run_start(haystack: list[str], needle: list[str]) -> int | None:
    return next(
        (index for index in range(len(haystack) - len(needle) + 1) if haystack[index : index + len(needle)] == needle),
        None,
    )


def starts_with_artist_then_title(name: list[str], artist: list[str], title: list[str]) -> bool:
    leading = next((index for index, word in enumerate(name) if not is_tag_word(word)), len(name))
    opening = name[leading:]

    if opening[: len(artist)] != artist:
        return False

    rest = opening[len(artist) :]
    repeated = title != artist and rest[: len(artist)] == artist
    after_artist = rest[len(artist) :] if repeated else rest
    tagged = next((index for index, word in enumerate(after_artist) if not is_tag_word(word)), len(after_artist))
    return any(after_artist[skip : skip + len(title)] == title for skip in range(tagged + 1))


def is_tag_word(word: str) -> bool:
    return word in TAG_WORDS or any(character.isdigit() for character in word)


def inside_another_title(name: str, title: list[str], artist: list[str]) -> bool:
    found = [
        part[:start]
        for part in (core(words(segment)) for segment in SEGMENT.split(name))
        for start in range(len(part) - len(title) + 1)
        if part[start : start + len(title)] == title
    ]
    return bool(found) and all(
        before and not is_tag_word(before[-1]) and before[-len(artist) :] != artist for before in found
    )


def closes_a_part(name: str, title: list[str]) -> bool:
    return any(
        part[start : start + len(title)] == title and all(is_tag_word(word) for word in part[start + len(title) :])
        for part in (core(words(segment)) for segment in SEGMENT.split(name))
        for start in range(len(part) - len(title) + 1)
    )


def titled_segment(name: str, title: list[str], extras: frozenset[str] = frozenset()) -> bool:
    segments = [after_numbers(core(words(segment))) for segment in SEGMENT.split(name)]
    return any(
        found[: len(title)] == title
        and all(
            is_tag_word(word) or word in extras
            for rest in [found[len(title) :], *segments[index + 1 :]]
            for word in rest
        )
        for index, found in enumerate(segments)
    )


def only_extras_before(raw: str, title: list[str], extras: frozenset[str]) -> bool:
    segments = [after_numbers(core(words(segment))) for segment in SEGMENT.split(raw)]
    index = next((index for index, found in enumerate(segments) if found[: len(title)] == title), len(segments))
    return all(word.isdigit() or is_tag_word(word) or word in extras for found in segments[:index] for word in found)


def scene_group(raw: str) -> set[str]:
    found = SCENE_GROUP.search(raw.strip())
    return set(words(found[1])) if found else set()


def stands_alone(release: ReleaseSpec, raw: str, title: list[str]) -> bool:
    extras = PLACEHOLDER_WORDS | set(words(release.label or "")) | set(words(release.catno or "")) | scene_group(raw)
    found = core(words(raw))
    start = next(
        (index for index, word in enumerate(found) if not (word.isdigit() or word in PLACEHOLDER_WORDS)), len(found)
    )
    rest = found[start:]
    alone = rest[: len(title)] == title and all(is_tag_word(word) or word in extras for word in rest[len(title) :])
    return (
        alone
        or after_catalogue_number(release, found, title, extras)
        or (titled_segment(raw, title, extras) and only_extras_before(raw, title, extras))
    )


def after_catalogue_number(release: ReleaseSpec, found: list[str], title: list[str], extras: frozenset[str]) -> bool:
    leading = PLACEHOLDER_WORDS | set(words(release.catno or ""))
    return any(
        found[index : index + len(title)] == title
        and all(word.isdigit() or word in leading for word in found[:index])
        and all(is_tag_word(word) or word in extras for word in found[index + len(title) :])
        for index in range(1, len(found))
    )


def opens_segment(name: str, title: list[str], artist: list[str]) -> bool:
    def opened(found: list[str]) -> bool:
        found = after_numbers(found)
        found = found[1:] if found[:1] and found[0] in LEADING_ARTICLES else found
        return found[: len(title)] == title

    segments = [after_numbers(core(words(segment))) for segment in SEGMENT.split(name)]
    return any(opened(found[len(artist) :]) if found[: len(artist)] == artist else opened(found) for found in segments)


def is_numbered_sequel(raw: str, following: str | None, title: list[str]) -> bool:
    return (
        following is not None
        and bool(SEQUEL_DIGIT.fullmatch(following))
        and following not in title
        and re.search(rf"\s{following}(?!\w)", raw) is not None
    )


def short_years(raw: str, year: int | None) -> set[str]:
    return {found[1] for found in SHORT_YEAR.finditer(raw)} | {
        found[-2:] for found in FULL_YEAR.findall(raw) if year is not None and int(found) != year
    }


def derivative(raw: str, name: list[str], title: list[str], year: int | None = None) -> str | None:
    start = run_start(name, title)
    following = name[start + len(title)] if start is not None and start + len(title) < len(name) else None
    preceding = name[start - 1] if start else None
    reasons = {
        "sequel": preceding == "more"
        or (following in SEQUEL_NUMERALS and following not in title)
        or is_numbered_sequel(raw, following, title),
        "alias": preceding == "aka",
        "another year's version": following is not None
        and following not in title
        and following in short_years(raw, year),
        "compilation": ("collection" not in title and has_run(name, [*title, "collection"]))
        or any(has_run(name, phrase) and not has_run(title, phrase) for phrase in COMPILATION_PHRASES)
        or ("sampler" in name and "sampler" not in title),
        "parts or stems": bool(set(name) & PARTS_WORDS) and not set(title) & PARTS_WORDS,
        "DJ edit": bool(set(name) & DJ_EDIT_WORDS) and not set(title) & DJ_EDIT_WORDS,
        "remix, live or bundle": any(
            set(name) & markers and not set(title) & markers for markers in (REMIX_WORDS, LIVE_WORDS, COLLECTION_WORDS)
        ),
    }
    return next((reason for reason, found in reasons.items() if found), None)


def names_a_sequel(file: FolderFile, title: list[str]) -> bool:
    found = core(words(file.name.rsplit(".", 1)[0]))
    start = run_start(found, title)
    position = next((index for index, word in enumerate(found) if TRACK_POSITION.fullmatch(word)), None)

    if start is None or position is None or start > position:
        return False

    following = found[start + len(title)] if start + len(title) < len(found) else None
    preceding = found[start - 1] if start else None
    return preceding == "more" or (following in SEQUEL_NUMERALS and following not in title)


def release_files(release: ReleaseSpec, files: Iterable[FolderFile]) -> list[FolderFile]:
    title = core(words(main_part(release.title)))
    return [file for file in files if not names_a_sequel(file, title)]


def core(found: list[str]) -> list[str]:
    return [word for word in found if word not in OPTIONAL_WORDS] or found


def has_run(haystack: list[str], needle: list[str]) -> bool:
    return any(haystack[start : start + len(needle)] == needle for start in range(len(haystack) - len(needle) + 1))


def after_numbers(name: list[str]) -> list[str]:
    leading = next((index for index, word in enumerate(name) if not word.isdigit()), len(name))
    return name[leading:]


def release_parent(folder: str) -> list[str]:
    parent, leaf = split_remote_path(folder)
    container = split_remote_path(parent)[0] if DISC_FOLDER.match(leaf.strip()) else parent
    return words(split_remote_path(container)[1])


def ends_the_name(after: list[str], followers: frozenset[str] | None) -> bool:
    return (
        followers is None
        or not after
        or is_tag_word(after[0])
        or after[0] in CREDIT_WORDS
        or after[0] in OPTIONAL_WORDS
        or after[0] in followers
    )


def artist_present(artist: list[str], candidate: FolderCandidate, followers: frozenset[str] | None = None) -> bool:
    if is_weak(artist):
        return "".join(release_parent(candidate.folder)) == "".join(artist)

    if len(artist) > 1:
        return set(artist) <= tokens(candidate.folder)

    *ancestors, parent, own = ["", "", *candidate.folder.split("\\")]
    opens_a_part = any(
        word == artist[0]
        and (not before or is_tag_word(before[-1]) or before[-1] in CREDIT_WORDS)
        and ends_the_name(after, followers)
        for found in (words(part) for part in NAME_SEPARATOR.split(own))
        for index, word in enumerate(found)
        for before, after in [(found[:index], found[index + 1 :])]
    )
    opens_parent = any(
        word == artist[0]
        and (not before or is_tag_word(before[-1]) or before[-1] in CREDIT_WORDS)
        and (after[:1] and after[0] in ARTIST_FOLDER_WORDS or ends_the_name(after, followers))
        for found in (words(part) for part in NAME_SEPARATOR.split(parent))
        for index, word in enumerate(found)
        for before, after in [(found[:index], found[index + 1 :])]
    )
    return (
        opens_parent
        or opens_a_part
        or any(after_numbers(words(main_part(ancestor))) == artist for ancestor in ancestors)
    )


def nearby(folder: str) -> set[str]:
    own, *above = reversed(folder.split("\\"))
    dated = list(takewhile(lambda part: not after_numbers(words(part)), above))
    return tokens(" ".join([own, *above[: len(dated) + 1]]))


def names_placeholder(artist: list[str], found: set[str]) -> bool:
    various = artist[0] in VARIOUS_WORDS
    return bool(found & VARIOUS_WORDS) if various else set(artist) <= found


def outside_title(folder: str, title: list[str]) -> set[str]:
    *above, own = folder.split("\\")
    found = core(words(own))
    start = next((index for index in range(len(found)) if title and found[index : index + len(title)] == title), None)
    kept = found if start is None else found[:start] + found[start + len(title) :]
    return tokens(" ".join(above)) | set(kept)


def named_outside_title(artist: list[str], title: list[str], folder: str) -> bool:
    named = artist[1:] if artist[0] == "the" else artist
    return (
        len(named) < 2
        or is_weak(artist)
        or has_run(title, named)
        or has_run(words(folder), named)
        or set(named) <= outside_title(folder, title)
    )


def credited(release: ReleaseSpec, artist: list[str], candidate: FolderCandidate, title: list[str] = ()) -> bool:
    if artist not in PLACEHOLDER_ARTISTS:
        followers = frozenset(words(release.artist)) | frozenset(words(release.title)) | {"dj"}
        return artist_present(artist, candidate, followers) and named_outside_title(
            core(artist), list(title), candidate.folder
        )

    label = words(release.label or "")
    return (
        names_placeholder(artist, nearby(candidate.folder))
        or (bool(label) and has_run(words(candidate.folder), label))
        or names_catalogue_number(release.catno, candidate.folder)
    )


def numbered_and_dated(release: ReleaseSpec, folder: str) -> bool:
    return (
        compact(release.title) == compact(release.catno or "")
        and str(release.year) in FULL_YEAR.findall(own_name(folder))
        and names_catalogue_number(release.catno, folder)
    )


def dated_before(year: int | None, name: str, title: str) -> bool:
    years = [int(found) for found in FULL_YEAR.findall(name) if found not in FULL_YEAR.findall(title)]
    return year is not None and bool(years) and max(years) < year


def named_mismatch(release: ReleaseSpec, candidate: FolderCandidate) -> str | None:
    artist = words(release.artist)
    title = core(words(main_part(release.title)))
    raw = main_part(own_name(candidate.folder))
    name = core(words(raw))
    together = starts_with_artist_then_title(name, artist, title)
    alone = name[: len(title)] == title and all(NUMBER_OR_DISC.fullmatch(word) for word in name[len(title) :])

    if is_later_disc(candidate.folder):
        return "later disc of a set"

    if not series_numbers(name) <= series_numbers(title):
        return "different volume or part"

    derived = derivative(raw, name, title, release.year)

    if derived:
        return derived

    if artist in PLACEHOLDER_ARTISTS and dated_before(release.year, own_name(candidate.folder), release.title):
        return "dated before the release"

    if is_placeholder(artist, title):
        if not names_catalogue_number(release.catno, candidate.folder):
            return "placeholder name without the catalogue number"

        return None if has_run(name, title) else "title not in the folder name"

    if artist in PLACEHOLDER_ARTISTS and numbered_and_dated(release, candidate.folder):
        return None

    if artist in PLACEHOLDER_ARTISTS and not stands_alone(release, raw, title):
        return "title not on its own under a placeholder artist"

    if (
        title in PLACEHOLDER_TITLES
        and names_catalogue_number(release.catno, candidate.folder)
        and artist_present(artist, candidate)
    ):
        return None

    if is_weak(title):
        matched = (together and closes_a_part(raw, title)) or (alone and artist_present(artist, candidate))
        return None if matched else "short title not next to the artist"

    if title != artist and title[: len(artist)] == artist:
        matched = has_run(name, artist + title) or (titled_segment(raw, title) and artist_present(artist, candidate))
        return None if matched else "title starting with the artist's name not on its own"

    if title == artist:
        matched = (
            has_run(name, artist + title)
            or (alone and release_parent(candidate.folder) == artist)
            or (
                after_numbers(name)[: len(artist)] == artist and names_catalogue_number(release.catno, candidate.folder)
            )
        )
        return None if matched else "self-titled release not named in full"

    if together:
        return None

    placed = len(title) > 1 or opens_segment(raw, title, artist)
    reasons = {
        "title not in the folder name": not alone and not has_run(name, title),
        "one-word title not opening a part": not alone
        and (not placed or (len(title) == 2 and title[0] == "the" and inside_another_title(raw, title, artist))),
        "artist not in the path": not credited(release, artist, candidate, title),
    }
    return next((reason for reason, failed in reasons.items() if failed), None)


def sides_match(release: ReleaseSpec, candidate: FolderCandidate) -> bool:
    sides = [side for side in SIDE_SEPARATOR.split(release.title) if side.strip()]
    matched = [named_mismatch(replace(release, title=side), candidate) is None for side in sides]
    return len(sides) > 1 and (
        all(matched) or (any(matched) and names_catalogue_number(release.catno, candidate.folder))
    )


def lead_of(artist: str, credit: re.Pattern[str], shortest: int) -> str | None:
    lead = credit.split(artist, maxsplit=1)[0].strip()
    return lead if lead and lead != artist.strip() and len(words(lead)) >= shortest else None


def side_artists(release: ReleaseSpec) -> list[str]:
    return [artist for artist in SIDE_SEPARATOR.split(release.artist) if artist.strip()]


def credits(release: ReleaseSpec) -> list[ReleaseSpec]:
    artists = side_artists(release)
    sides = [artist for artist in artists if len(artists) > 1]
    guests = [lead for artist in artists if (lead := lead_of(artist, GUEST_CREDIT, 1))]
    return [release, *(replace(release, artist=artist) for artist in [*sides, *guests])]


def partner_credits(release: ReleaseSpec) -> list[ReleaseSpec]:
    leads = [lead for artist in side_artists(release) if (lead := lead_of(artist, PARTNER_CREDIT, 2))]
    return [replace(release, artist=lead) for lead in leads]


def leads_the_name(release: ReleaseSpec, candidate: FolderCandidate) -> bool:
    lead = words(release.artist)
    return (
        names_catalogue_number(release.catno, candidate.folder)
        or after_numbers(words(own_name(candidate.folder)))[: len(lead)] == lead
    )


def names_another_record(release: ReleaseSpec, folder: str) -> bool:
    catno = compact(release.catno or "")
    extras = PLACEHOLDER_WORDS | set(words(release.label or "")) | set(words(release.catno or "")) | {"untitled", "ep"}
    named = [
        segment
        for segment in SEGMENT.split(own_name(folder))
        if [word for word in words(segment) if not (is_tag_word(word) or word in extras or catno in word)]
    ]
    return len(named) > 1


def numbered_parts(catno: str) -> tuple[str, str] | None:
    found = re.fullmatch(r"([a-z]{3,})[\s._-]*(\d+)", catno.strip().lower())
    return (found[1], found[2]) if found else None


def names_another_catalogue_number(release: ReleaseSpec, folder: str) -> bool:
    numbers = [parts for parts in map(numbered_parts, (release.catno or "").split(",")) if parts]
    name = own_name(folder).lower()
    return not names_catalogue_number(release.catno, folder) and any(
        len(found) == len(digits) and int(found) != int(digits)
        for prefix, digits in numbers
        for found in re.findall(rf"(?<![a-z0-9]){re.escape(prefix)}[\s._-]*(\d+)(?!\d)", name)
    )


def titled_by_catalogue_number(release: ReleaseSpec, candidate: FolderCandidate) -> bool:
    artist = words(release.artist)
    return (
        compact(release.title) == compact(release.catno or "")
        and names_catalogue_number(release.catno, candidate.folder)
        and credited(release, artist, candidate)
        and not (artist in PLACEHOLDER_ARTISTS and names_another_record(release, candidate.folder))
    )


def bracket_dropped_by_catalogue_number(release: ReleaseSpec, candidate: FolderCandidate) -> bool:
    shortened = TRAILING_BRACKET.sub("", release.title)
    return (
        shortened != release.title
        and names_catalogue_number(release.catno, candidate.folder)
        and named_mismatch(replace(release, title=shortened), candidate) is None
    )


def matches_as_credited(release: ReleaseSpec, candidate: FolderCandidate) -> bool:
    return (
        named_mismatch(release, candidate) is None
        or sides_match(release, candidate)
        or titled_by_catalogue_number(release, candidate)
        or bracket_dropped_by_catalogue_number(release, candidate)
    )


def only_dj_edits(release: ReleaseSpec, candidate: FolderCandidate) -> bool:
    return (
        bool(candidate.files)
        and not tokens(release.title) & DJ_EDIT_WORDS
        and all(tokens(file.name) & DJ_EDIT_WORDS for file in candidate.files)
    )


def only_featured(release: ReleaseSpec, folder: str) -> bool:
    found = words(own_name(folder))
    artist = words(release.artist)
    first_feature = next((index for index, word in enumerate(found) if word in FEATURE_WORDS), None)
    starts = [index for index in range(len(found)) if artist and found[index : index + len(artist)] == artist]
    return first_feature is not None and bool(starts) and min(starts) > first_feature


def later_remix(release: ReleaseSpec, candidate: FolderCandidate) -> bool:
    years = [int(year) for year in FULL_YEAR.findall(own_name(candidate.folder))]
    audio = [file.name for file in candidate.files if is_audio(file.name)]
    remixes = (
        bool(audio) and not tokens(release.title) & REMIX_WORDS and all(tokens(name) & REMIX_WORDS for name in audio)
    )
    return (
        release.year is not None
        and bool(years)
        and min(years) >= release.year + LATER_RECORD_GAP
        and (remixes or only_featured(release, candidate.folder))
    )


def album_for_an_ep(release: ReleaseSpec, candidate: FolderCandidate) -> bool:
    return (
        "ep" in words(release.title)
        and "ep" not in words(own_name(candidate.folder))
        and sum(is_audio(file.name) for file in candidate.files) > MOST_EP_TRACKS
    )


def names_another_year(file: FolderFile, title: list[str], year: int | None) -> bool:
    raw = file.name.rsplit(".", 1)[0]
    found = core(words(raw))
    start = run_start(found, title)
    after = found[start + len(title) :] if start is not None else []
    following = after[0] if after else None
    return (
        following is not None
        and following not in title
        and str(year) not in found
        and not set(after[1:2]) & REMASTER_WORDS
        and (
            FULL_YEAR.fullmatch(following) is not None
            or following in {short[1] for short in TIGHT_SHORT_YEAR.finditer(raw)}
        )
    )


def another_years_tracks(release: ReleaseSpec, candidate: FolderCandidate) -> bool:
    title = core(words(main_part(release.title)))
    return any(names_another_year(file, title, release.year) for file in candidate.files)


def ends_a_title(word: str) -> bool:
    return any(character.isdigit() for character in word) or is_tag_word(word) or word in OPTIONAL_WORDS


def named_by_catalogue_number(release: ReleaseSpec, candidate: FolderCandidate, reason: str) -> bool:
    title = [word for word in core(words(main_part(release.title))) if word != "and"]
    name = [word for word in words(own_name(candidate.folder)) if word != "and"]
    following = [
        name[start + len(title) : start + len(title) + 1]
        for start in range(len(name) - len(title) + 1)
        if title and name[start : start + len(title)] == title
    ]
    return (
        reason in CATALOGUE_NUMBER_OVERRIDES
        and compact("".join(title)) != compact(release.catno or "")
        and any(not after or ends_a_title(after[0]) for after in following)
        and names_catalogue_number(release.catno, candidate.folder)
    )


def mismatch(release: ReleaseSpec, candidate: FolderCandidate) -> str | None:
    if in_sample_library(candidate.folder):
        return "in a sample library"

    if in_unfinished_downloads(candidate.folder):
        return "in someone's unfinished downloads"

    if in_video_editing(candidate.folder):
        return "in a video editor's files"

    reason = named_mismatch(release, candidate)
    credited_otherwise = any(matches_as_credited(credit, candidate) for credit in credits(release)) or any(
        matches_as_credited(credit, candidate) and leads_the_name(credit, candidate)
        for credit in partner_credits(release)
    )
    named = None if reason and (credited_otherwise or named_by_catalogue_number(release, candidate, reason)) else reason
    tracks = {
        "another of the label's catalogue numbers": names_another_catalogue_number(release, candidate.folder),
        "only DJ edits": only_dj_edits(release, candidate),
        "another year's version": another_years_tracks(release, candidate),
        "a later remix": later_remix(release, candidate),
        "an album, not the EP": album_for_an_ep(release, candidate),
    }
    return named or next((found for found, failed in tracks.items() if failed), None)


def matches_release(release: ReleaseSpec, candidate: FolderCandidate) -> bool:
    return mismatch(release, candidate) is None


def rejection(
    release: ReleaseSpec, formats: tuple[str, ...], min_bitrate: int, candidate: FolderCandidate
) -> str | None:
    if not candidate.files:
        return "no usable audio files"

    reasons = {
        "format not wanted": bool(formats) and candidate.extension not in formats,
        "below the minimum bitrate": candidate.bitrate is not None and candidate.bitrate < min_bitrate,
    }
    return mismatch(release, candidate) or next((reason for reason, failed in reasons.items() if failed), None)


def without_shared_prefix(names: list[str]) -> list[str]:
    if len(names) < 2:
        return names
    shared = os.path.commonprefix(names)
    cut = max((index + 1 for index, character in enumerate(shared) if character in " ._-"), default=0)
    return [name[cut:] for name in names]


def skips_sides(names: list[str]) -> bool:
    positions = [VINYL_POSITION.match(name) for name in names]
    if not names or not all(positions):
        return False
    sides = {
        side: sorted(int(p[2]) for p in positions if p[1].lower() == side) for side in {p[1].lower() for p in positions}
    }
    letters = sorted(sides)
    return letters != [chr(ord("a") + n) for n in range(max(len(letters), 2))] or any(
        numbers != list(range(1, len(numbers) + 1)) for numbers in sides.values()
    )


def skips_tracks(names: list[str]) -> bool:
    if skips_sides(without_shared_prefix(names)):
        return True
    numbers = [TRACK_NUMBER.match(name) for name in without_shared_prefix(names)]
    found = sorted(int(number[1]) for number in numbers if number)
    one_disc = not any(DISC_AND_TRACK.match(name) for name in names)
    return (
        one_disc
        and len(names) == len(found) == len(set(found))
        and found not in (list(range(len(found))), list(range(1, len(found) + 1)))
    )


def stubs(files: list[tuple[str, int]]) -> int:
    sizes = [size for path, size in files if is_audio(path) and "htoa" not in path.lower()]
    return sum(size < STUB_SIZE and size * 20 < max(sizes) for size in sizes)


def is_partial(tracks: int, copies: list[int]) -> bool:
    return bool(copies) and tracks < median(copies)


def is_high_quality(candidate: FolderCandidate) -> bool:
    return candidate.extension in LOSSLESS_EXTENSIONS or (candidate.bitrate or 0) >= HIGH_BITRATE


def folder_sort_key(
    formats: tuple[str, ...], typical_tracks: float, candidate: FolderCandidate
) -> tuple[bool, bool, bool, int, int, bool, int, int, int]:
    return (
        candidate.tracks < typical_tracks,
        format_rank(formats, candidate.extension),
        not is_high_quality(candidate),
        not candidate.has_free_slots,
        -candidate.tracks,
        candidate.extension not in LOSSLESS_EXTENSIONS,
        -(candidate.bitrate or 0),
        candidate.queue_size,
        -candidate.upload_speed,
    )


def assessed(
    release: ReleaseSpec, results: Iterable[SearchResult], formats: tuple[str, ...], min_bitrate: int
) -> list[tuple[FolderCandidate, str | None]]:
    candidates = (
        replace(candidate, files=tuple(release_files(release, single_format(candidate.files, formats))))
        for result in results
        for candidate in folders_of(result)
    )
    return [(candidate, rejection(release, formats, min_bitrate, candidate)) for candidate in candidates]


def rank_folders(
    release: ReleaseSpec,
    results: Iterable[SearchResult],
    formats: tuple[str, ...] = (),
    min_bitrate: int = 0,
    limit: int = 10,
) -> list[FolderCandidate]:
    accepted = [candidate for candidate, reason in assessed(release, results, formats, min_bitrate) if reason is None]
    typical_tracks = median(candidate.tracks for candidate in accepted) if accepted else 0
    return sorted(accepted, key=partial(folder_sort_key, formats, typical_tracks))[:limit]


def rejected_folders(
    release: ReleaseSpec,
    results: Iterable[SearchResult],
    formats: tuple[str, ...] = (),
    min_bitrate: int = 0,
    limit: int = 50,
) -> list[tuple[FolderCandidate, str]]:
    wanted = set(words(release.artist) + words(release.title))
    rejected = [
        (candidate, reason)
        for candidate, reason in assessed(release, results, formats, min_bitrate)
        if reason is not None
    ]

    def closeness(item: tuple[FolderCandidate, str]) -> tuple[int, str, str]:
        candidate = item[0]
        return (-len(wanted & set(words(candidate.folder))), candidate.username, candidate.folder)

    return sorted(rejected, key=closeness)[:limit]
