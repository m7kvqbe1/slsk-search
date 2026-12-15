import asyncio

from aioslsk.search.model import SearchRequest
from factories import file_data, search_result

from slsk_search.config import Config
from slsk_search.credentials import Credentials
from slsk_search.network import AioslskGateway, search_all, service_settings


class FakeSearches:
    def __init__(self):
        self.sent: list[str] = []
        self.removed: list[int] = []

    async def search(self, query: str) -> SearchRequest:
        self.sent.append(query)
        ticket = len(self.sent)
        return SearchRequest(ticket=ticket, query=query, results=[search_result(f"user{ticket}", [file_data("x.mp3")])])

    def remove_request(self, request: SearchRequest | int) -> None:
        self.removed.append(request.ticket)


def test_search_all_sends_normalised_queries_and_reports_each_one():
    searches = FakeSearches()
    completed: dict[str, list[str]] = {}

    def on_complete(query, results):
        completed[query] = [result.username for result in results]

    asyncio.run(search_all(searches, ["A - One", "B - Two", "C - Three"], 0, 2, on_complete))

    assert searches.sent == ["A One", "B Two", "C Three"]
    assert sorted(searches.removed) == [1, 2, 3]
    assert completed == {"A - One": ["user1"], "B - Two": ["user2"], "C - Three": ["user3"]}


def test_files_nobody_asked_for_stay_out_of_the_downloads_folder(tmp_path):
    config = Config(home=tmp_path / "home", downloads_dir=tmp_path / "Music" / "Soulseek")

    settings = service_settings(config, Credentials("tom", "secret"))

    assert settings.shares.download == str(tmp_path / "home" / "unrequested")


class FakeEvents:
    def register(self, event, listener) -> None:
        pass


class LoggedOutClient:
    def __init__(self):
        self.session = None
        self.logins = 0
        self.events = FakeEvents()
        self.searches = FakeSearches()

    async def login(self) -> None:
        self.logins += 1
        self.session = object()


def test_a_search_after_a_failed_reconnect_logs_back_in_first():
    client = LoggedOutClient()

    asyncio.run(AioslskGateway(client).search("A - One", 0))

    assert (client.logins, client.searches.sent) == (1, ["A One"])


def test_a_search_while_logged_in_does_not_log_in_again():
    client = LoggedOutClient()
    client.session = object()

    asyncio.run(AioslskGateway(client).search("A - One", 0))

    assert client.logins == 0
