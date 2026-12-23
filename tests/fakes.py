from aioslsk.search.model import SearchResult

from slsk_search.folders import FolderFile
from slsk_search.network import TransferStatus


class Clock:
    def __init__(self, now: float = 1_000_000):
        self.now = now

    def __call__(self) -> float:
        return self.now


class FakeGateway:
    def __init__(
        self,
        results: dict[str, list[SearchResult]] | None = None,
        listings: dict[tuple[str, str], list[FolderFile]] | None = None,
        auto_complete: bool = False,
    ):
        self.results = results or {}
        self.listings = listings or {}
        self.auto_complete = auto_complete
        self.transfers: dict[tuple[str, str], TransferStatus] = {}
        self.queued: list[tuple[str, str, str]] = []
        self.discarded: list[tuple[str, str]] = []
        self.searched: list[str] = []
        self.rescans = 0
        self.inbox: list[tuple[str, str]] = []
        self.sent: list[tuple[str, str]] = []

    async def search(self, query: str, window: float) -> list[SearchResult]:
        self.searched.append(query)
        return self.results.get(query, [])

    async def list_folder(self, username: str, folder: str) -> list[FolderFile] | None:
        return self.listings.get((username, folder))

    async def download(self, username: str, remote_path: str, local_path: str) -> None:
        self.queued.append((username, remote_path, local_path))
        self.transfers[(username, remote_path)] = (
            TransferStatus("complete", 1000, None) if self.auto_complete else TransferStatus("queued", 0, None)
        )

    def transfer_status(self, username: str, remote_path: str) -> TransferStatus | None:
        return self.transfers.get((username, remote_path))

    async def discard(self, username: str, remote_path: str) -> None:
        self.discarded.append((username, remote_path))
        self.transfers.pop((username, remote_path), None)

    def download_speed(self) -> float:
        return 0.0

    def messages(self) -> list[tuple[str, str]]:
        received, self.inbox = self.inbox, []
        return received

    async def send_message(self, username: str, text: str) -> None:
        self.sent.append((username, text))

    async def rescan_shares(self) -> tuple[int, int]:
        self.rescans += 1
        return (1, 20)

    def set_all(
        self,
        username: str,
        state: str,
        received: int = 1000,
        reason: str | None = None,
        remotely_queued: bool = False,
    ) -> None:
        for key in [key for key in self.transfers if key[0] == username]:
            self.transfers[key] = TransferStatus(state, received, reason, remotely_queued)
