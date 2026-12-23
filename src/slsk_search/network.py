import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Protocol

from aioslsk.client import SoulSeekClient
from aioslsk.commands import PeerGetDirectoryContentCommand, PrivateMessageCommand
from aioslsk.events import PrivateMessageEvent
from aioslsk.exceptions import AioSlskException
from aioslsk.search.model import SearchRequest, SearchResult
from aioslsk.settings import (
    CredentialsSettings,
    ListeningSettings,
    NetworkSettings,
    ReconnectSettings,
    ServerSettings,
    Settings,
    SharedDirectorySettingEntry,
    SharesSettings,
    UpnpSettings,
)
from aioslsk.shares.cache import SharesShelveCache
from aioslsk.transfer.model import Transfer, TransferDirection
from aioslsk.transfer.state import TransferState

from .config import Config
from .credentials import Credentials
from .folders import FolderFile, to_folder_file
from .queries import normalise_query

TRANSFER_STATES = {
    TransferState.UNSET: "queued",
    TransferState.VIRGIN: "queued",
    TransferState.QUEUED: "queued",
    TransferState.INITIALIZING: "downloading",
    TransferState.DOWNLOADING: "downloading",
    TransferState.INCOMPLETE: "incomplete",
    TransferState.COMPLETE: "complete",
    TransferState.FAILED: "failed",
    TransferState.ABORTED: "aborted",
    TransferState.PAUSED: "paused",
}

FOLDER_LISTING_TIMEOUT = 30

logger = logging.getLogger(__name__)


class SearchManager(Protocol):
    async def search(self, query: str) -> SearchRequest: ...

    def remove_request(self, request: SearchRequest | int) -> None: ...


@dataclass(frozen=True, slots=True)
class TransferStatus:
    state: str
    received: int
    reason: str | None
    remotely_queued: bool = False


class Gateway(Protocol):
    async def search(self, query: str, window: float) -> list[SearchResult]: ...

    async def list_folder(self, username: str, folder: str) -> list[FolderFile] | None: ...

    async def download(self, username: str, remote_path: str, local_path: str) -> None: ...

    def transfer_status(self, username: str, remote_path: str) -> TransferStatus | None: ...

    async def discard(self, username: str, remote_path: str) -> None: ...

    def download_speed(self) -> float: ...

    async def rescan_shares(self) -> tuple[int, int]: ...

    def messages(self) -> list[tuple[str, str]]: ...

    async def send_message(self, username: str, text: str) -> None: ...


def build_settings(username: str, password: str, port: int, upnp: bool) -> Settings:
    return Settings(
        credentials=CredentialsSettings(username=username, password=password),
        shares=SharesSettings(scan_on_start=False),
        network=NetworkSettings(
            listening=ListeningSettings(port=port, obfuscated_port=port + 1),
            upnp=UpnpSettings(enabled=upnp),
        ),
    )


def service_settings(config: Config, credentials: Credentials) -> Settings:
    return Settings(
        credentials=CredentialsSettings(username=credentials.username, password=credentials.password),
        shares=SharesSettings(
            scan_on_start=bool(config.shared_dirs),
            download=str(config.unrequested_dir),
            directories=[SharedDirectorySettingEntry(path=str(path)) for path in config.shared_dirs],
        ),
        network=NetworkSettings(
            server=ServerSettings(reconnect=ReconnectSettings(auto=True)),
            listening=ListeningSettings(port=config.listen_port, obfuscated_port=config.listen_port + 1),
            upnp=UpnpSettings(enabled=config.upnp),
        ),
    )


@asynccontextmanager
async def connected_client(settings: Settings, data_dir: str | None = None) -> AsyncIterator[SoulSeekClient]:
    shares_cache = SharesShelveCache(data_dir) if data_dir else None
    async with SoulSeekClient(settings, shares_cache=shares_cache) as client:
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


def join_remote(folder: str, name: str) -> str:
    separator = "\\" if "\\" in folder else "/"
    return name if name.startswith(folder) else f"{folder}{separator}{name}"


class AioslskGateway:
    def __init__(self, client: SoulSeekClient):
        self.client = client
        self.inbox: list[tuple[str, str]] = []
        client.events.register(PrivateMessageEvent, self.receive)

    async def receive(self, event: PrivateMessageEvent) -> None:
        self.inbox.append((event.message.user.name, event.message.message))

    def messages(self) -> list[tuple[str, str]]:
        received, self.inbox = self.inbox, []
        return received

    async def send_message(self, username: str, text: str) -> None:
        await self.client.execute(PrivateMessageCommand(username, text))

    async def search(self, query: str, window: float) -> list[SearchResult]:
        if self.client.session is None:
            logger.warning("logged out after a reconnect, logging back in")
            await self.client.login()

        return await search(self.client.searches, query, window)

    async def list_folder(self, username: str, folder: str) -> list[FolderFile] | None:
        try:
            directories = await self.client.execute(
                PeerGetDirectoryContentCommand(username, folder), response=True, timeout=FOLDER_LISTING_TIMEOUT
            )
        except (TimeoutError, AioSlskException, OSError):
            return None

        files = [
            to_folder_file(item)
            for directory in directories or []
            if directory.name == folder
            for item in directory.files
        ]
        return [FolderFile(join_remote(folder, file.remote_path), file.size, file.bitrate) for file in files] or None

    def find(self, username: str, remote_path: str) -> Transfer | None:
        return self.client.transfers.find_transfer(username, remote_path, TransferDirection.DOWNLOAD)

    async def download(self, username: str, remote_path: str, local_path: str) -> None:
        existing = self.find(username, remote_path)

        if existing is not None:
            if existing.state.VALUE != TransferState.COMPLETE:
                await existing.state.queue()
            return

        transfer = Transfer(username, remote_path, TransferDirection.DOWNLOAD)
        transfer.local_path = local_path
        added = await self.client.transfers.add(transfer)
        await added.state.queue()

    def transfer_status(self, username: str, remote_path: str) -> TransferStatus | None:
        transfer = self.find(username, remote_path)

        if transfer is None:
            return None

        return TransferStatus(
            TRANSFER_STATES.get(transfer.state.VALUE, "queued"),
            transfer.bytes_transfered,
            transfer.fail_reason or transfer.abort_reason,
            transfer.remotely_queued,
        )

    async def discard(self, username: str, remote_path: str) -> None:
        transfer = self.find(username, remote_path)

        if transfer is not None:
            await self.client.transfers.remove(transfer)

    def download_speed(self) -> float:
        return self.client.transfers.get_download_speed()

    async def rescan_shares(self) -> tuple[int, int]:
        await self.client.shares.scan()
        return self.client.shares.get_stats()
