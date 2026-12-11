"""State what the database must contain, working only from the Access table.

This module reads the original table and writes ``expected.json``. It shares no
code with the transform or the loader: every rule here is written from the
source data directly, so a mistake in the pipeline shows up as a difference
rather than being repeated on both sides.

    poetry run python -m etl.verify.oracle

Checks that compare free text (defendant and officer names, content types,
results) are deliberately structural: the same words must appear, nothing may be
invented, nothing may be lost. They do not repeat the pipeline's own parsing.
"""

import json
import math
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from etl.verify import source

OUTPUT = Path(__file__).resolve().parent.parent / "data" / "modded" / "expected.json"
MEMO_RESIDUE = "\u00ff\u00fe"
EARLIEST_YEAR = 2000
MAX_BAGS_PER_FORM = 5
NAME_NOISE = {
    "unknown",
    "and",
    "cont",
    "inq",
    "inqs",
    "inquiries",
    "continuing",
    "enquiries",
    "none",
    "nil",
}
SURNAMES = (
    "marchant",
    "huisman",
    "chapman",
    "sha",
    "knight",
    "shepherd",
    "lander",
    "cranfield",
    "patrick",
)
SME_PHRASE = "subsamples placed into security movement envelope"
# A real police rank at the start of an officer's text. "Sworn Officer" and
# "Unsworn Officer" are certificate labels, not ranks, so they do not count.
RANK_AT_START = re.compile(
    r"^(?:conveying officer\s*[-:]?\s*)?(?:"
    r"senior constable|s/c\b|s/constable|s/contable|detective|det\b|"
    r"sergeant|sgt\b|police constable|pc\b|p/c\b|1/c\b|first class|"
    r"constable|inspector)",
    re.IGNORECASE,
)

TAG = re.compile(r"\b([A-Z]{1,3})(\d{3,})((?:[-/]\d+)*)")

CONTENT_WORDS = [
    ("plant material", "plant_material"),
    ("seedling", "seedling"),
    ("root ball", "rootball"),
    ("rootball", "rootball"),
    ("root", "rootball"),
    ("stalk", "stalk"),
    ("stem", "stem"),
    ("cutting", "cutting"),
    ("striking", "cutting"),
    ("seed", "seed"),
    ("mushroom", "mushroom"),
    ("poppy", "poppy"),
    ("tablet", "tablet"),
    ("head", "head"),
    ("plant", "plant"),
]


def clean_text(value: Any) -> str:
    return source.normalise_text(str(value or "").split(MEMO_RESIDUE, 1)[0])


def squash(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def expected_tags(cell: str) -> List[str]:
    """Tags in a Tag Number cell. A hyphen after a tag is a range to the number
    given (``T367926-44`` runs to ``T367944``); ``T53951-2-3`` lists three; a
    slash gives one further tag (``T53948/50``)."""
    cell = cell.upper()
    property_pairs = re.findall(r"\d{6,}\s+PS#\s+\d+/\d+", cell)
    if property_pairs:
        return list(dict.fromkeys(property_pairs))
    tags: List[str] = []
    if not TAG.search(cell):
        return list(dict.fromkeys(re.findall(r"\b\d{5,}\b", cell)))
    # A comma-separated item that is only digits, as long as the digits of a
    # prefixed tag in the same cell, is that series with its prefix left off.
    lengths = {len(d): p for p, d in re.findall(r"\b([A-Z]+)(\d{4,5})\b", cell)}
    items = [item.strip() for item in re.split(r",|&|\band\b", cell)]
    cell = ", ".join(
        (
            lengths[len(item)] + item
            if re.fullmatch(r"\d{4,5}", item) and len(item) in lengths
            else item
        )
        for item in items
    )
    for prefix, digits, tail in TAG.findall(cell):
        tags.append(prefix + digits)
        current = digits
        for separator, suffix in re.findall(r"([-/])(\d+)", tail):
            end = current[: max(0, len(current) - len(suffix))] + suffix
            if separator == "-" and int(end) > int(current):
                tags.extend(
                    prefix + str(n).zfill(len(current))
                    for n in range(int(current) + 1, int(end) + 1)
                )
            else:
                tags.append(prefix + end)
            current = end
    return list(dict.fromkeys(tags))


UNITS = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
TEENS = [
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
TENS = [
    "",
    "",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
]


def count_in_words(text: str) -> Optional[int]:
    """A Quantity of Bags cell as a number, written in digits or words up to 99."""
    text = text.strip().lower()
    if text.isdigit():
        return int(text)
    spelled = {}
    for n in range(1, 100):
        if n < 10:
            words = UNITS[n]
        elif n < 20:
            words = TEENS[n - 10]
        else:
            words = (TENS[n // 10] + " " + UNITS[n % 10]).strip()
        spelled[words] = n
        spelled[words.replace(" ", "-")] = n
    return spelled.get(re.sub(r"\s+", " ", text))


def content_types(description: str) -> List[str]:
    text = description.lower()
    found: List[str] = []
    for word, content_type in CONTENT_WORDS:
        if word in text:
            text = text.replace(word, " ")
            if content_type not in found:
                found.append(content_type)
    return found


STATEMENT = re.compile(
    r"identif|unable|inable|unabe|could not|cannot|not able|confirm|found not|"
    r"probably|appear|observed|not a species|not cannabis|did not contain|undetermined"
)


def result_classes(narrative: str) -> Set[str]:
    """Every result class the narrative states about the material.

    Only sentences that make a statement about identification count; sentences
    that merely mention cannabis (for example a leaf lacking its hairs) do not.
    """
    classes: Set[str] = set()
    protected = re.sub(r"\bnos?\.", "no", narrative, flags=re.IGNORECASE)
    for sentence in re.split(r"(?<=[.;])\s*(?=[A-Z])", protected):
        low = sentence.lower()
        if not STATEMENT.search(low):
            continue
        if re.search(r"resealed|subsample|handed over", low) and not re.search(
            r"unable|inable|unabe|could not", low
        ):
            # An identification that runs on into the resealing still counts.
            head = re.split(r",? (?:and|which (?:was|were)) resealed", low)[0]
            if head == low or "identified" not in head:
                continue
            low = head
        if re.search(r"not (be )?cannabis|found not to be|did not contain", low):
            classes.add("not_cannabis")
        elif re.search(
            r"unable|inable|unabe|could not|cannot|insufficient|not able|"
            r"too [a-z ]{3,20} to (be )?identif|not suitable for identification|"
            r"identity (was|is|were) undetermined",
            low,
        ):
            classes.add(
                "degraded"
                if re.search(
                    r"decompos|deteriorat|decay|degrad|rotten|rotted|mould", low
                )
                else "inconclusive"
            )
        elif re.search(
            r"papaver|poppy|catha|khat|psilocybe|malvaceae|not a species", low
        ):
            classes.add("not_cannabis")
        elif "cannabis" in low:
            classes.add("cannabis_sativa")
        # One sentence can state two results: "I identified the seeds as
        # Cannabis sativa, and the plant material as Papaver somniferum".
        if re.search(r"\bidentified\b[^.]*\bas cannabis", low):
            classes.add("cannabis_sativa")
    return classes


def _note_class(sentence: str) -> Optional[str]:
    """The result a Section C sentence states, read independently of the transform."""
    low = sentence.lower()
    if re.match(r"\s*(sub-?samples?|security movement envelope)", low):
        return None
    if re.search(r",\s*\d+\s+not\b|\b\d+ of which\b|\bsome of\b|same as", low):
        return None
    negative = re.search(
        r"not (been )?identified as cannabis|\bnot (be )?cannabis|\bno cannabis|"
        r"not of any known prohibited|did not contain cannabis",
        low,
    )
    other = re.search(
        r"papaver|poppy|catha|khat|psilocybe|malvaceae|acacia|rose seeds", low
    )
    positive = re.search(
        r"(identified as|of|contained|is|are|was|were) (\w+ ){0,4}cannabis|cannabis (sativa|seeds?|plants?|seedlings?)",
        low,
    )
    doubt = re.search(
        r"(unable|inable|cannot|can ?not|can'?t|\bcant\b|could not|not able|insufficient|not sufficient|uncertain|not identifiable|beyond recognition|too (degraded|decomposed|far decomposed))",
        low,
    )
    if positive and other and not negative:
        return None
    if other and doubt and not negative:
        return None
    if negative or (other and not positive):
        if re.search(
            r"(probably|possibly) not|uncertain|insufficient|not sufficient", low
        ):
            return "inconclusive"
        return "not_cannabis"
    if positive and re.search(
        r"(possibly|probably|may be|might be)[^.]*cannabis|requires? testing|chem centre",
        low,
    ):
        return "inconclusive"
    if doubt:
        if not re.search(
            r"identif|idenity|idenfity|confirm|recogni|uncertain|sufficient|degraded|decomposed",
            low,
        ):
            return None
        decayed = re.search(
            r"decompos|deteriorat|decay|degrad|rotten|rotting|mould|putri|liquif|disinte",
            low,
        )
        return "degraded" if decayed else "inconclusive"
    if positive and re.search(
        r"identif|confirm|\bare\b|\bis\b|contained|of cannabis", low
    ):
        return "cannabis_sativa"
    return None


def resealed_as(narrative: str, tags: List[str]) -> Dict[str, str]:
    """New bag tag to original bag, when the narrative reseals one bag per bag.

    Tags in the narrative that are not original bags and not in a subsample
    sentence are the new bags, listed in the order of the original ones.
    """
    protected = re.sub(r"\bnos?\.", "no", narrative, flags=re.IGNORECASE)
    new: List[str] = []
    for sentence in re.split(r"(?<=[.;])\s*(?=[A-Z])", protected):
        if "subsample" in sentence.lower():
            continue
        for prefix, digits, _ in TAG.findall(sentence.upper()):
            tag = prefix + digits
            if tag not in tags and tag not in new:
                new.append(tag)
    return dict(zip(new, tags)) if len(new) == len(tags) else {}


def section_c_results(
    section_c: str, tags: List[str], narrative: str = ""
) -> Dict[str, Any]:
    """Results Section C states: per listed bag, for the certificate, and unplaced."""
    by_digits: Dict[str, List[str]] = {}
    for tag in tags:
        by_digits.setdefault(re.sub(r"\D", "", tag).lstrip("0"), []).append(tag)
    for new_tag, original in resealed_as(narrative, tags).items():
        same = by_digits.setdefault(re.sub(r"\D", "", new_tag).lstrip("0"), [])
        if original not in same:
            same.append(original)

    def listed(text: str) -> Tuple[List[str], bool]:
        mentioned = [p + d for p, d, _ in TAG.findall(text.upper())]
        mentioned += re.findall(r"\bbag(?: number| no\.?)?\s+(\d{5,})\b", text, re.I)
        hits = []
        for m in mentioned:
            match = by_digits.get(re.sub(r"\D", "", m).lstrip("0"), [])
            if len(match) == 1 and match[0] not in hits:
                hits.append(match[0])
        return hits, bool(mentioned)

    by_tag: Dict[str, Set[str]] = {}
    general: Set[str] = set()
    unplaced: Set[str] = set()
    for line in section_c.splitlines():
        line_bags, line_names = listed(line)
        protected = re.sub(r"\bnos?\.", "no", line, flags=re.IGNORECASE)
        for sentence in re.split(r"(?<=[.;])\s*(?=[A-Z])", protected):
            cls = _note_class(sentence)
            if cls is None:
                continue
            bags, names = listed(sentence)
            if not names:
                bags, names = line_bags, line_names
            if bags:
                for tag in bags:
                    by_tag.setdefault(tag, set()).add(cls)
            elif names:
                unplaced.add(cls)  # names a tag the oracle cannot place
            else:
                general.add(cls)
    return {
        "by_tag": {t: sorted(c) for t, c in by_tag.items()},
        "general": sorted(general),
        "unplaced": sorted(unplaced),
    }


def name_tokens(text: str) -> List[str]:
    return sorted(
        token
        for token in re.findall(r"[a-z][a-z'’-]*", text.lower())
        if token not in NAME_NOISE and len(token) > 1
    )


def parse_date(value: Any) -> Optional[date]:
    return source.mdb_date(value)


def resolve_dates(rows: List[Dict[str, Any]]) -> List[Dict[str, Optional[str]]]:
    """Receipt and certification dates, correcting only years before 2000."""
    out: List[Dict[str, Optional[str]]] = []
    previous: Optional[date] = None
    for row in rows:
        receipt = parse_date(row["Receipt Date"])
        certified = parse_date(row["Certification Date"])
        good = lambda d: d is not None and d.year >= EARLIEST_YEAR  # noqa: E731
        use_receipt = (
            receipt if good(receipt) else (certified if good(certified) else previous)
        )
        use_certified = (
            certified if good(certified) or certified is None else use_receipt
        )
        out.append(
            {
                "receipt": use_receipt.isoformat() if use_receipt else None,
                "certified": use_certified.isoformat() if use_certified else None,
                "corrected": (receipt != use_receipt or certified != use_certified),
            }
        )
        previous = use_receipt or previous
    return out


def build(
    mdb_rows: Optional[List[Dict[str, Any]]] = None,
    csv_rows: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """Expected values for every certificate.

    With no arguments the local export files are read. The in-app import passes
    the rows from the uploaded bundle instead; the CSV comparison runs only when
    CSV rows are available.
    """
    if mdb_rows is None:
        mdb_rows = source.load_mdb()
        csv_rows = source.load_csv() if source.CSV_PATH.exists() else None
    differences = (
        source.compare_csv_with_mdb(csv_rows, mdb_rows) if csv_rows is not None else []
    )
    rows = sorted(mdb_rows, key=lambda r: int(r["Certificate Number"]))
    dates = resolve_dates(rows)

    certificates = []
    for row, resolved in zip(rows, dates):
        number = int(row["Certificate Number"])
        reference = clean_text(row["Police Reference Number"])
        narrative = squash(clean_text(row["Result"]))
        tag_cell = clean_text(row["Tag Number"])
        description = clean_text(row["Description"])
        if not tag_cell and expected_tags(description):
            # Certificate 1922 has its tags typed into the Description column.
            tag_cell, description = description, ""
        tags = expected_tags(tag_cell)
        # Bags the certificate examined but did not list in Tag Number.
        for text, pattern in (
            (
                clean_text(row["Other Matters"]),
                r"received \w+ (?:other|additional|further) [^.]*",
            ),
            (description, r"and one bag (?:number|no\.?) [A-Za-z]{1,3}\d+"),
        ):
            for found in re.findall(pattern, text, re.IGNORECASE):
                for tag in expected_tags(found):
                    if tag not in tags:
                        tags.append(tag)
        extras = {
            label: squash(clean_text(row[label]))
            for label in ("Location", "Quantity Sub Sampled", "New Bag Numbers")
            if squash(clean_text(row[label]))
        }
        quantity = squash(clean_text(row["Quantity of Bags"]))
        if not tags:
            extras["Quantity of Bags (no tag numbers recorded)"] = quantity
        elif quantity and count_in_words(quantity) != len(tags):
            extras["Quantity of Bags as recorded"] = quantity
        officer_cell = squash(clean_text(row["Police Officer"]))
        officer_expected = bool(
            re.search(
                r"\d{4,6}|officer|constable|sergeant|inspector|detective|\bdet\b|"
                r"\bpc\b|[a-z0-9]/c\b|sgt",
                officer_cell,
                re.IGNORECASE,
            )
        )
        if officer_cell and not officer_expected:
            extras["Police Officer (not recognised as an officer)"] = officer_cell
        officer_parts = re.split(
            r"\s+on\s+be[a-z]*\s+of\s*[-:.]*\s*", officer_cell, maxsplit=1, flags=re.I
        )
        officer_parts += [""] * (2 - len(officer_parts))
        rank_stated = {
            role: bool(part and RANK_AT_START.match(part))
            for role, part in zip(("submitting", "requesting"), officer_parts)
        }
        without_behalf = re.sub(
            r"\bon\s+be[a-z]*\s+of\b", "on-behalf", officer_cell, flags=re.I
        )
        station_matches = re.findall(
            r"\b(?:of|from|fo|for)\s+(?!(?:sworn|unsworn)\b)([A-Za-z].*?)\.?$",
            without_behalf,
            re.I,
        )
        station_text = station_matches[-1].strip() if station_matches else ""
        if re.search(
            r"\d{4,}|^(?:sworn|unsworn|officer|constable|detective|sergeant|senior|first)\b",
            station_text,
            re.I,
        ):
            station_text = ""  # an officer's name and rank, not a place
        section_c_raw = clean_text(row["Other Matters"])
        envelopes = set()
        for line in section_c_raw.splitlines():
            text = squash(line).rstrip(".")
            if text.lower().startswith(SME_PHRASE + " "):
                envelopes.add(text[len(SME_PHRASE) :].strip())
        envelope = envelopes.pop() if len(envelopes) == 1 else ""
        surnames = [
            s for s in SURNAMES if s in clean_text(row["Approved Botanist"]).lower()
        ]
        certificates.append(
            {
                "cert": number,
                "case_number": reference or f"CRT-{number}",
                "receipt_date": resolved["receipt"],
                "cert_date": resolved["certified"],
                "date_corrected": resolved["corrected"],
                "tags": tags or ["UNKNOWN"],
                "tag_cell": squash(tag_cell),
                "quantity_cell": clean_text(row["Quantity of Bags"]),
                "content_types": content_types(description),
                "narrative_types": content_types(narrative),
                "description": description,
                "result_classes": sorted(result_classes(narrative)),
                "section_c_results": section_c_results(
                    clean_text(row["Other Matters"]), tags or ["UNKNOWN"], narrative
                ),
                "narrative": narrative,
                "section_c": squash(section_c_raw),
                "envelope": envelope if len(envelope) <= 20 else "",
                "botanist_surnames": surnames,
                "defendant_tokens": name_tokens(clean_text(row["Defendant"])),
                "defendant_cell": squash(clean_text(row["Defendant"])),
                "officer_cell": officer_cell,
                "officer_expected": officer_expected,
                "station_text": station_text,
                "rank_stated": rank_stated,
                "officer_badges": sorted(
                    set(
                        re.findall(
                            r"(?:PD)?(\d{4,6})\b", clean_text(row["Police Officer"])
                        )
                    )
                ),
                "comments": squash(clean_text(row["Comments"])),
                "extras": extras,
            }
        )

    case_numbers = {c["case_number"] for c in certificates}
    forms = sum(math.ceil(len(c["tags"]) / MAX_BAGS_PER_FORM) for c in certificates)
    return {
        "source_row_count": len(rows),
        "csv_compared": csv_rows is not None,
        "csv_mdb_differences": differences,
        "fees_all_zero": all(
            str(r["Identification Fee"]).replace("$", "") in ("0.00", "None", "")
            for r in rows
        ),
        "mailmerge_all_false": all(
            str(r["MailMerge"]).lower() == "false" for r in rows
        ),
        "totals": {
            "certificates": len(certificates),
            "cases": len(case_numbers),
            "forms": forms,
            "bags": sum(len(c["tags"]) for c in certificates),
        },
        "certificates": certificates,
    }


def main() -> int:
    expected = build()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as handle:
        json.dump(expected, handle, indent=1, ensure_ascii=False)
    totals = expected["totals"]
    print(
        f"expected.json: {totals['certificates']} certificates, {totals['cases']} cases, "
        f"{totals['forms']} forms, {totals['bags']} bags; "
        f"{len(expected['csv_mdb_differences'])} CSV/MDB differences "
        "(expected: the damaged reference numbers and four memo artefacts)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
