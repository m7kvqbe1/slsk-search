import re
import sys
from pathlib import Path

WORD_CHARACTER = re.compile(r"[^\W_]")


def parse_queries(text: str) -> list[str]:
    lines = (line.strip() for line in text.splitlines())
    return list(dict.fromkeys(line for line in lines if line and not line.startswith("#")))


def read_text(source: Path) -> str:
    return sys.stdin.read() if str(source) == "-" else source.read_text(encoding="utf-8")


def read_queries(source: Path) -> list[str]:
    return parse_queries(read_text(source))


def normalise_query(query: str) -> str:
    return " ".join(term for term in query.split() if WORD_CHARACTER.search(term))
