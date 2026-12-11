"""Repairs for the parsed defendants of a legacy certificate.

Most later certificates write each defendant as "SURNAME, Given Names", with
the surname in capitals. The defendant domain splits on commas and word
counts, which goes wrong for surnames of more than one word ("VAN DER HOEVEN,
Peter Alexander"), for a second person written without a separator
("LEOPARDI, Roberto Emanuele BAWDON, Jim") and for a shared surname
("OBORNE, Shelly Denelle & Mark"). In those cells the capitals mark where each
surname starts and ends, so they are read again from that.
"""

import json
import re
from typing import Any, Dict, List, Optional

TOKEN = re.compile(r"[A-Za-z][A-Za-z'\-]*\.?(?:[A-Za-z]\.)*|[,;/&]|\band\b", re.I)
SEPARATORS = {";", "/", "&", "and"}
INITIALS = re.compile(r"(?:[A-Za-z]\.)+|[A-Z]")


def _is_surname_word(word: str) -> bool:
    return len(word) > 1 and word.isupper() and not INITIALS.fullmatch(word)


def _title(word: str) -> str:
    cased = "-".join(
        "'".join(part.capitalize() for part in piece.split("'"))
        for piece in word.split("-")
    )
    if re.match(r"Mc[a-z]", cased):
        cased = "Mc" + cased[2:].capitalize()
    return cased


def _given(word: str) -> str:
    if INITIALS.fullmatch(word):
        return word.upper()
    return _title(word) if _is_surname_word(word) else word


def _starts_person(tokens: List[str], index: int) -> bool:
    """Whether capitals after given names begin the next person's surname.

    They do when a comma comes before them or after the run of capitals
    ("..., GRAY, Troy" or "... BAWDON, Jim"); otherwise they are a given name
    written in capitals ("POI Howard GEORGE").
    """
    if index and tokens[index - 1] == ",":
        return True
    end = index
    while end < len(tokens) and _is_surname_word(tokens[end]):
        end += 1
    return end < len(tokens) and tokens[end] == ","


def read_capitalised(cell: str) -> Optional[List[Dict[str, str]]]:
    """The defendants of a cell that marks surnames with capitals, else None."""
    text = re.sub(r"\s+", " ", cell or "").strip()
    has_given = re.search(r"\b(?!and\b)[A-Z]?[a-z]{2,}\b", text)
    if not has_given or not any(_is_surname_word(w) for w in text.split()):
        return None
    tokens = TOKEN.findall(text)
    people: List[Dict[str, List[str]]] = []
    current = {"last": [], "given": []}

    def flush() -> None:
        if current["last"] or current["given"]:
            people.append(current.copy())
        current["last"], current["given"] = [], []

    for index, token in enumerate(tokens):
        following = tokens[index + 1] if index + 1 < len(tokens) else ""
        if token.lower() in SEPARATORS:
            flush()
        elif token == ",":
            continue
        elif _is_surname_word(token) or (
            not current["last"] and not current["given"] and following == ","
        ):
            if current["given"]:
                if not _starts_person(tokens, index):
                    current["given"] = current["given"] + [token]
                    continue
                flush()
            current["last"] = current["last"] + [token]
        else:
            current["given"] = current["given"] + [token]
    flush()

    result = []
    for person in people:
        given = list(person["given"])
        trailing = []
        while not person["last"] and given and _is_surname_word(given[-1]):
            # Given names first, then the surname: "John Arthur BOWMAN".
            trailing.insert(0, given.pop())
        person = {"last": person["last"] or trailing, "given": given}
        last = person["last"] or (result[-1]["last_words"] if result else [])
        if not last:
            return None
        result.append({"last_words": last, "given": person["given"]})
    return [
        {
            "given_names": " ".join(_given(w) for w in p["given"]),
            "last_name": " ".join(_title(w) for w in p["last_words"]),
        }
        for p in result
    ]


def _key(people: List[Dict[str, Any]]) -> List[str]:
    return [
        f"{(p.get('given_names') or '').casefold()}|{(p.get('last_name') or '').casefold()}"
        for p in people
    ]


def repair_defendants(parsed: Any, raw_cell: str) -> List[Dict[str, Any]]:
    """The defendants with the defects above repaired, as a plain list."""
    if isinstance(parsed, str):
        parsed = json.loads(parsed) if parsed.strip() else []
    parsed = [dict(p) for p in parsed or [] if isinstance(p, dict)]
    for person in parsed:
        given = person.get("given_names") or ""
        person["given_names"] = " ".join(_given(w) for w in given.split())
    if not parsed:
        return parsed
    reread = read_capitalised(raw_cell)
    if reread and _key(reread) != _key(parsed):
        return reread
    return parsed
