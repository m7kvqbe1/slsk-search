import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Protocol

from aioslsk.client import SoulSeekClient
from aioslsk.search.model import SearchRequest, SearchResult
from aioslsk.settings import (
    CredentialsSettings,
    ListeningSettings,
    NetworkSettings,
    Settings,
    SharesSettings,
    UpnpSettings,
)

from .queries import normalise_query


class SearchManager(Protocol):
    async def search(self, query: str) -> SearchRequest: ...

    def remove_request(self, request: SearchRequest | int) -> None: ...


def build_settings(username: str, password: str, port: int, upnp: bool) -> Settings:
    return Settings(
        credentials=CredentialsSettings(username=username, password=password),
        shares=SharesSettings(scan_on_start=False),
        network=NetworkSettings(
            listening=ListeningSettings(port=port, obfuscated_port=port + 1),
            upnp=UpnpSettings(enabled=upnp),
        ),
    )


@asynccontextmanager
async def connected_client(settings: Settings) -> AsyncIterator[SoulSeekClient]:
    async with SoulSeekClient(settings) as client:
        await client.login()
        yield client


async def search(searches: SearchManager, query: str, window: float) -> list[SearchResult]:
    request = await searches.search(normalise_query(query))
    await asyncio.sleep(window)
    searches.remove_request(request)
    return list(request.results)


async def search_all(
    searches: SearchManager,
    queries: list[str],
    window: float,
    concurrency: int,
    on_complete: Callable[[str, list[SearchResult]], None],
) -> None:
    semaphore = asyncio.Semaphore(concurrency)

    async def run(query: str) -> None:
        async with semaphore:
            on_complete(query, await search(searches, query, window))

    await asyncio.gather(*(run(query) for query in queries))
