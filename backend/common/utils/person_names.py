"""Name keys used to recognise the same person written in different ways."""

import re
from typing import Optional

TITLES = {"dr", "prof", "professor", "mr", "mrs", "ms", "miss"}


def _tokens(text: str) -> list:
    cleaned = re.sub(r"[^a-z\s'-]", " ", (text or "").lower())
    return [token for token in re.split(r"[\s,]+", cleaned) if token]


def person_key(given_names: Optional[str], last_name: Optional[str]) -> str:
    """A key equal for "LANDER, Nicholas S", "Nicholas Lander" and "N. Lander".

    Titles and single-letter initials are dropped and the rest sorted, so word
    order and middle initials do not matter.
    """
    tokens = [
        token
        for token in _tokens(f"{given_names or ''} {last_name or ''}")
        if token not in TITLES and len(token) > 1
    ]
    return " ".join(sorted(tokens))
