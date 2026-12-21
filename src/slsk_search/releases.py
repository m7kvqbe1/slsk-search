import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .queries import normalise_query, parse_queries, read_text

UNSAFE_PATH_CHARACTERS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
TOKEN = re.compile(r"[^\W_]+")
UNDECOMPOSABLE = str.maketrans({"ø": "o", "æ": "ae", "œ": "oe", "ß": "ss", "ł": "l", "đ": "d", "ð": "d", "þ": "th"})
OTHER_CREDITS = re.compile(r"(?:\s+/\s+|\s*&|\s*,|\s+(?:feat|ft|featuring|vs|presents|pres)\b\.?\s).*$", re.IGNORECASE)
OTHER_SIDES = re.compile(r"\s+/\s+.*$")
BRACKETED = re.compile(r"\([^)]*\)|\[[^\]]*\]")
PLACEHOLDER_NAMES = frozenset({"various", "various artists", "va", "unknown artist", "unknown"})
RECORD_FORMATS = frozenset({"ep", "lp"})
DOTTED_INITIALS = re.compile(r"(?<![^\W_])(?:[^\W\d_]\.)+[^\W\d_]?(?![^\W_])")
DISCOGS_SUFFIX = re.compile(r"\s*\(\d+\)$|\*$")
TEXT_FIELDS = ("label", "catno")


class ReleaseListError(ValueError):
    pass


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
    def queries(self) -> list[str]:
        artist = "" if self.artist.casefold() in PLACEHOLDER_NAMES else OTHER_CREDITS.sub("", self.artist)
        title = BRACKETED.sub(" ", OTHER_SIDES.sub("", self.title))
        kept = [word for word in title.split() if re.sub(r"[^a-z]", "", word.casefold()) not in RECORD_FORMATS]
        core = normalise_query(" ".join([artist, *kept]))
        named = tokens(f"{self.query} {core}")
        numbers = [query for query in catalogue_queries(self.catno) if not tokens(query) <= named]
        return list(dict.fromkeys(query for query in (self.query, core, *numbers) if query))

    @property
    def directory_name(self) -> str:
        name = f"{self.artist} - {self.title}" if self.artist else self.title
        return UNSAFE_PATH_CHARACTERS.sub("_", name).strip(" .") or "untitled"


def catalogue_queries(catno: str | None) -> list[str]:
    joined = [re.sub(r"[^A-Za-z0-9]", "", number) for number in (catno or "").split(",")]
    return list(dict.fromkeys(number for number in joined if is_distinctive(number)))


def is_distinctive(number: str) -> bool:
    return len(number) >= 5 and bool(re.search(r"[A-Za-z]", number)) and bool(re.search(r"\d", number))


def parse_release(line: str) -> ReleaseSpec:
    artist, separator, title = line.partition(" - ")
    return ReleaseSpec(line, artist.strip(), title.strip()) if separator else ReleaseSpec(line, "", line.strip())


def plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold().translate(UNDECOMPOSABLE))
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def words(text: str) -> list[str]:
    joined = DOTTED_INITIALS.sub(lambda match: match.group().replace(".", ""), text)
    return TOKEN.findall(plain(joined))


def tokens(text: str) -> set[str]:
    return set(words(text))


def clean_artist(artist: str) -> str:
    return DISCOGS_SUFFIX.sub("", artist.strip()).strip()


def optional_text(value: object) -> str | None:
    text = value.strip() if isinstance(value, str) else ""
    return None if text.casefold() in ("", "none") else text


def item_problem(item: object) -> str | None:
    if not isinstance(item, dict):
        return "not an object"

    for field in ("artist", "title"):
        if not isinstance(item.get(field), str) or not item[field].strip():
            return f"{field} must be text"

    year = item.get("year")

    if year is not None and (isinstance(year, bool) or not isinstance(year, int)):
        return "year must be a whole number"

    for field in TEXT_FIELDS:
        if item.get(field) is not None and not isinstance(item[field], str):
            return f"{field} must be text"

    if not tokens(f"{item['artist']} {item['title']}"):
        return "nothing to search for in artist or title"

    return None


def to_spec(item: dict[str, object]) -> ReleaseSpec:
    artist = clean_artist(item["artist"])
    title = item["title"].strip()
    return ReleaseSpec(
        f"{artist} - {title}",
        artist,
        title,
        item.get("year") or None,
        optional_text(item.get("label")),
        optional_text(item.get("catno")),
    )


def parse_items(data: object) -> tuple[list[ReleaseSpec], list[str]]:
    if not isinstance(data, list):
        raise ReleaseListError("expected a JSON list of releases")

    problems = [(number, item_problem(item)) for number, item in enumerate(data, start=1)]
    specs = [to_spec(item) for item, (_, problem) in zip(data, problems) if problem is None]
    return specs, [f"item {number}: {problem}" for number, problem in problems if problem]


def read_releases(source: Path) -> tuple[list[ReleaseSpec], list[str]]:
    text = read_text(source)

    if not text.lstrip().startswith("["):
        lines = parse_queries(text)
        return (
            [parse_release(line) for line in lines if tokens(line)],
            [f"nothing to search for in '{line}'" for line in lines if not tokens(line)],
        )

    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ReleaseListError(f"{source} is not valid JSON: {error}") from error

    return parse_items(data)
