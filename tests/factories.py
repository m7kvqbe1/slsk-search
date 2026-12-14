from aioslsk.protocol.primitives import Attribute, AttributeKey, FileData
from aioslsk.search.model import SearchResult


def file_data(
    filename: str, size: int = 5_000_000, bitrate: int | None = None, duration: int | None = None
) -> FileData:
    known = {AttributeKey.BITRATE: bitrate, AttributeKey.DURATION: duration}
    attributes = [Attribute(key.value, value) for key, value in known.items() if value]
    return FileData(unknown=1, filename=filename, filesize=size, extension="", attributes=attributes)


def search_result(
    username: str,
    items: list[FileData],
    has_free_slots: bool = True,
    queue_size: int = 0,
    avg_speed: int = 100_000,
) -> SearchResult:
    return SearchResult(
        ticket=1,
        username=username,
        has_free_slots=has_free_slots,
        avg_speed=avg_speed,
        queue_size=queue_size,
        shared_items=items,
    )
