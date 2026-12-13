import re
from dataclasses import dataclass

from .queries import normalise_query

UNSAFE_PATH_CHARACTERS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
TOKEN = re.compile(r"[^\W_]+")


@dataclass(frozen=True, slots=True)
class ReleaseSpec:
    line: str
    artist: str
    title: str
    year: int | None = None
    label: str | None = None
    catno: str | None = None

    @property
    def query(self) -> str:
        return normalise_query(f"{self.artist} {self.title}")

    @property
    def directory_name(self) -> str:
        name = f"{self.artist} - {self.title}" if self.artist else self.title
        return UNSAFE_PATH_CHARACTERS.sub("_", name).strip(" .") or "untitled"


def parse_release(line: str) -> ReleaseSpec:
    artist, separator, title = line.partition(" - ")
    return ReleaseSpec(line, artist.strip(), title.strip()) if separator else ReleaseSpec(line, "", line.strip())


def tokens(text: str) -> set[str]:
    return set(TOKEN.findall(text.casefold()))
