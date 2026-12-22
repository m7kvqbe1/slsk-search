import re

CHECK_WORDS = re.compile(r"\b(?:human|bots?|whitelist\w*|verif\w*)\b", re.IGNORECASE)
QUOTED = re.compile(r"\b(?:type|reply with)\s+[\"“”']([^\"“”']{1,30})[\"“”']", re.IGNORECASE)
BRACKETED = re.compile(r"\btype the word between these brackets\b.*?\[\s*([^\]]{1,30}?)\s*\]", re.IGNORECASE)
WORD = re.compile(r"[\w-]+")


def answer(text: str) -> str | None:
    if not CHECK_WORDS.search(text):
        return None

    found = QUOTED.search(text) or BRACKETED.search(text)
    word = found.group(1).strip() if found else ""
    return word if WORD.fullmatch(word) else None
