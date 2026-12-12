from collections.abc import Iterable
from dataclasses import dataclass
from functools import partial
from pathlib import PureWindowsPath

from aioslsk.protocol.primitives import AttributeKey, FileData
from aioslsk.search.model import SearchResult

LOSSLESS_EXTENSIONS = frozenset({"flac", "wav", "aif", "aiff", "alac", "ape", "wv"})


@dataclass(frozen=True, slots=True)
class Match:
    username: str
    path: str
    filename: str
    extension: str
    size_bytes: int
    bitrate: int | None
    duration_seconds: int | None
    sample_rate: int | None
    bit_depth: int | None
    has_free_slots: bool
    upload_speed: int
    queue_size: int


@dataclass(frozen=True, slots=True)
class Criteria:
    formats: tuple[str, ...] = ()
    min_bitrate: int = 0
    free_slots_only: bool = False
    limit: int = 10


def file_extension(path: str) -> str:
    return PureWindowsPath(path).suffix.lstrip(".").lower()


def to_match(result: SearchResult, item: FileData) -> Match:
    attributes = item.get_attribute_map()
    return Match(
        username=result.username,
        path=item.filename,
        filename=PureWindowsPath(item.filename).name,
        extension=file_extension(item.filename),
        size_bytes=item.filesize,
        bitrate=attributes.get(AttributeKey.BITRATE),
        duration_seconds=attributes.get(AttributeKey.DURATION),
        sample_rate=attributes.get(AttributeKey.SAMPLE_RATE),
        bit_depth=attributes.get(AttributeKey.BIT_DEPTH),
        has_free_slots=result.has_free_slots,
        upload_speed=result.avg_speed,
        queue_size=result.queue_size,
    )


def to_matches(results: Iterable[SearchResult]) -> list[Match]:
    return [to_match(result, item) for result in results for item in result.shared_items]


def accepts(criteria: Criteria, match: Match) -> bool:
    return all(
        (
            not criteria.formats or match.extension in criteria.formats,
            match.bitrate is None or match.bitrate >= criteria.min_bitrate,
            not criteria.free_slots_only or match.has_free_slots,
        )
    )


def format_rank(formats: tuple[str, ...], extension: str) -> int:
    return formats.index(extension) if extension in formats else len(formats)


def sort_key(formats: tuple[str, ...], match: Match) -> tuple[bool, int, bool, int, int, int]:
    return (
        not match.has_free_slots,
        format_rank(formats, match.extension),
        match.extension not in LOSSLESS_EXTENSIONS,
        -(match.bitrate or 0),
        match.queue_size,
        -match.upload_speed,
    )


def rank(matches: Iterable[Match], criteria: Criteria) -> list[Match]:
    accepted = filter(partial(accepts, criteria), matches)
    return sorted(accepted, key=partial(sort_key, criteria.formats))[: criteria.limit]
