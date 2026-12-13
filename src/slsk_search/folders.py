import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import partial

from aioslsk.protocol.primitives import AttributeKey, FileData
from aioslsk.search.model import SearchResult

from .matches import LOSSLESS_EXTENSIONS, file_extension, format_rank
from .releases import ReleaseSpec, tokens, words

AUDIO_EXTENSIONS = LOSSLESS_EXTENSIONS | {"mp3", "m4a", "aac", "ogg", "oga", "opus", "wma"}
DISC_FOLDER = re.compile(r"^(cd|disc|disk)\s*\d+$", re.IGNORECASE)
NUMBER_OR_DISC = re.compile(r"\d+|(cd|disc|disk)\d*")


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
    audio = [file for file in files if is_audio(file.remote_path)]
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
    return [file for file in audio if file.extension == chosen]


def to_folder_file(item: FileData) -> FolderFile:
    return FolderFile(item.filename, item.filesize, item.get_attribute_map().get(AttributeKey.BITRATE))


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


def is_weak(title: list[str]) -> bool:
    return all(word.isdigit() or len(word) == 1 for word in title)


def title_in_name(artist: list[str], title: list[str], name: list[str]) -> bool:
    if not is_weak(title):
        return set(title) <= set(name)

    alone = name[: len(title)] == title and all(NUMBER_OR_DISC.fullmatch(word) for word in name[len(title) :])
    leading = next((index for index, word in enumerate(name) if not word.isdigit()), len(name))
    return alone or name[leading : leading + len(artist + title)] == artist + title


def matches_release(release: ReleaseSpec, candidate: FolderCandidate) -> bool:
    artist = words(release.artist)
    return set(artist) <= tokens(candidate.folder) and title_in_name(
        artist, words(release.title), words(own_name(candidate.folder))
    )


def acceptable(formats: tuple[str, ...], min_bitrate: int, candidate: FolderCandidate) -> bool:
    bitrate = candidate.bitrate
    return all(
        (
            not formats or candidate.extension in formats,
            bitrate is None or bitrate >= min_bitrate,
        )
    )


def folder_sort_key(formats: tuple[str, ...], candidate: FolderCandidate) -> tuple[bool, int, int, bool, int, int, int]:
    return (
        not candidate.has_free_slots,
        format_rank(formats, candidate.extension),
        -candidate.tracks,
        candidate.extension not in LOSSLESS_EXTENSIONS,
        -(candidate.bitrate or 0),
        candidate.queue_size,
        -candidate.upload_speed,
    )


def rank_folders(
    release: ReleaseSpec,
    results: Iterable[SearchResult],
    formats: tuple[str, ...] = (),
    min_bitrate: int = 0,
    limit: int = 10,
) -> list[FolderCandidate]:
    candidates = (
        replace(candidate, files=tuple(single_format(candidate.files, formats)))
        for result in results
        for candidate in folders_of(result)
    )
    relevant = (candidate for candidate in candidates if matches_release(release, candidate))
    accepted = filter(partial(acceptable, formats, min_bitrate), relevant)
    return sorted(accepted, key=partial(folder_sort_key, formats))[:limit]
