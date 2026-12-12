import re
import sys
from pathlib import Path

WORD_CHARACTER = re.compile(r"[^\W_]")


def parse_queries(text: str) -> list[str]:
    lines = (line.strip() for line in text.splitlines())
    return list(dict.fromkeys(line for line in lines if line and not line.startswith("#")))


def read_queries(source: Path) -> list[str]:
    text = sys.stdin.read() if str(source) == "-" else source.read_text(encoding="utf-8")
    return parse_queries(text)


def normalise_query(query: str) -> str:
    return " ".join(term for term in query.split() if WORD_CHARACTER.search(term))
