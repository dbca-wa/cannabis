"""Results stated in a legacy certificate's Section C ("Other Matters").

Section B (the Result column) holds the identification sentence. Botanists often
recorded a bag's result in Section C instead: a bag too degraded to identify, a
bag that was not cannabis, or, on some certificates, the only result at all
("All bags were too degraded to identify."). This module reads those statements
and combines them with the Section B result for each bag.

Rules, from most to least specific:

* A Section C statement that names a bag sets that bag's result. A bag is named
  by its tag, by the tag of the bag it was resealed into, or by the same digits
  when the tag was mistyped with a different prefix.
* A Section C statement that names no bag applies to every bag not named
  elsewhere. Where Section B states a result for them, the two must agree, or
  Section C must narrow it (an "inconclusive" Section B and a Section C that
  says the material was degraded or not cannabis). Otherwise the source
  contradicts itself and the bags carry the legacy value ``mixed`` so a person
  checks them.
* A statement about bags that are not on the certificate is left alone; its text
  is kept with the certificate's Section C.
"""

import json
import re
from typing import Dict, List, Optional, Set, Tuple

from .bags import (
    CANNABIS,
    DEGRADED,
    INCONCLUSIVE,
    MIXED,
    NOT_CANNABIS,
    PENDING,
    expand_tags,
    split_sentences,
)

# A sentence counts only when it is about identification; "Cannot discern the
# number of plants" is not.
ABOUT_IDENTIFICATION = re.compile(
    r"identif|idenity|idenfity|confirm|cannabis|papaver|poppy|catha|khat|"
    r"psilocybe|malvaceae|species|uncertain|degraded|decomposed|deteriorated|recognition"
)
PACKAGING = re.compile(
    r"^(?:sub-?samples?|security movement envelope)|"
    r"\b(?:placed into|transferred to|removed to)\b.*\benvelope\b"
)
NOT_CANNABIS_TEXT = re.compile(
    r"\bnot (?:been )?identified as cannabis|\bno cannabis\b|\bnot (?:be )?cannabis\b|"
    r"\bnot of any known prohibited species|\bnot a species of (?:the genus )?cannabis|"
    r"did not contain cannabis|found not to be"
)
OTHER_SPECIES = re.compile(
    r"papaver|poppy|catha|khat|psilocybe|malvaceae|acacia|rose seeds"
)
# "probably not cannabis" or "insufficient material, probably not cannabis" is
# a doubt, so the bag is inconclusive; "not cannabis but probably rose seeds" is
# not, because the doubt is about what else it was.
HEDGED = re.compile(
    r"\b(?:probably|possibly) not\b|uncertain|insufficient|not sufficient"
)
UNABLE = re.compile(
    r"\b(?:unable|inable|unabe)\b|not able|could not|\bcan ?not\b|\bcan'?t\b|\bcant\b|"
    r"insufficient|not sufficient|uncertain|not identifiable|beyond recognition|"
    r"\btoo (?:\w+ )?\w+(?: to (?:be )?identif\w*)?"
)
DETERIORATED = re.compile(
    r"decompos|deteriorat|decay|degrad|rotten|rotting|mould|mold|putri|liquif|disinte"
)
# "possibly Cannabis sativa but requires testing" is a doubt, not an identification.
DOUBTFUL_CANNABIS = re.compile(
    r"\b(?:possibly|probably|may be|might be)\b[^.]*cannabis|requires? testing|chem(?:istry)? centre"
)
# "the same as the seeds in bag T1" names T1 only for comparison.
COMPARISON = re.compile(r"\b(?:same as|similar to|as in)\b[^.;]*", re.I)
CANNABIS_FOUND = re.compile(
    r"(?:identified as|is|are|was|were|contained|of) (?:\w+ ){0,4}cannabis|"
    r"cannabis (?:seeds?|seedlings?|plants?|sativa)"
)
# "12 packets, 1 not Cannabis" describes part of a bag, not the whole of it.
PART_OF_BAG = re.compile(r",\s*\d+\s+not\b|\b\d+ of which\b|\bsome of\b")
BARE_BAG_NUMBER = re.compile(r"\bbag(?: number| no\.?)?\s+(\d{5,})\b", re.I)


def classify_note_sentence(sentence: str) -> Optional[str]:
    """The result one Section C sentence states for the bags it covers, or None."""
    low = sentence.lower()
    if not ABOUT_IDENTIFICATION.search(low) or PACKAGING.search(low):
        return None
    if PART_OF_BAG.search(low):
        return None
    says_cannabis = bool(CANNABIS_FOUND.search(low))
    negative = bool(NOT_CANNABIS_TEXT.search(low))
    unable = bool(UNABLE.search(low))
    if says_cannabis and OTHER_SPECIES.search(low) and not negative:
        # A bag holding cannabis and something else: Section B covers it.
        return None
    if OTHER_SPECIES.search(low) and unable and not negative:
        # Another species plus material that could not be identified.
        return None
    if negative or (OTHER_SPECIES.search(low) and not says_cannabis):
        return INCONCLUSIVE if HEDGED.search(low) else NOT_CANNABIS
    if says_cannabis and DOUBTFUL_CANNABIS.search(low):
        return INCONCLUSIVE
    if unable:
        if not re.search(
            r"identif|idenity|idenfity|confirm|uncertain|insufficient|sufficient", low
        ):
            # "too degraded" alone reads as a result; "too small" does not.
            if not DETERIORATED.search(low):
                return None
        return DEGRADED if DETERIORATED.search(low) else INCONCLUSIVE
    if says_cannabis:
        return CANNABIS
    return None


def _digits(tag: str) -> str:
    return re.sub(r"\D", "", tag).lstrip("0")


def resolve_bags(
    text: str, tags: List[str], new_to_original: Dict[str, str]
) -> Tuple[List[str], bool]:
    """Bags on the certificate that ``text`` names, and whether it names any tag."""
    text = COMPARISON.sub(" ", text)
    named = expand_tags(text) + BARE_BAG_NUMBER.findall(text)
    if not named:
        return [], False
    by_digits: Dict[str, Set[str]] = {}
    for tag in tags:
        by_digits.setdefault(_digits(tag), set()).add(tag)
    for new, original in new_to_original.items():
        by_digits.setdefault(_digits(new), set()).add(original)
    found: List[str] = []
    for tag in named:
        if tag in tags:
            hit = tag
        elif tag in new_to_original:
            hit = new_to_original[tag]
        else:
            candidates = by_digits.get(_digits(tag), set())
            hit = next(iter(candidates)) if len(candidates) == 1 else None
        if hit and hit not in found:
            found.append(hit)
    return found, True


def note_statements(
    section_c: str, tags: List[str], new_to_original: Dict[str, str]
) -> Tuple[List[Tuple[List[str], str]], List[str]]:
    """Result statements in Section C.

    Returns ``(statements, other_bag_statements)``: each statement is the list
    of certificate bags it names (empty when it names none) and its result. A
    sentence without a tag takes the tags of the line it sits in ("Bag T1 had
    root ball only. Unable to identify.").
    """
    statements: List[Tuple[List[str], str]] = []
    elsewhere: List[str] = []
    for line in re.split(r"[\r\n]+", section_c or ""):
        line_bags, line_names_tags = resolve_bags(line, tags, new_to_original)
        for sentence in split_sentences(line):
            result = classify_note_sentence(sentence)
            if result is None:
                continue
            bags, names_tags = resolve_bags(sentence, tags, new_to_original)
            if not names_tags:
                bags, names_tags = line_bags, line_names_tags
            if names_tags and not bags:
                elsewhere.append(sentence)
                continue
            statements.append((bags, result))
    return statements, elsewhere


def _combine(section_b: str, section_c: str) -> Optional[str]:
    """One bag's result from a Section B and a Section C result, or None on conflict."""
    if section_b in (PENDING, section_c):
        return section_c
    if section_b == INCONCLUSIVE and section_c in (DEGRADED, NOT_CANNABIS):
        return section_c
    if section_b == DEGRADED and section_c == INCONCLUSIVE:
        return section_b
    return None


def apply_section_c(
    determinations: Dict[str, str],
    basis: str,
    named_in_b: Set[str],
    section_c: str,
    new_to_original: Dict[str, str],
) -> Tuple[Dict[str, str], str]:
    """Combine Section C result statements with the Section B results per bag."""
    tags = list(determinations)
    statements, _elsewhere = note_statements(section_c, tags, new_to_original)
    if not statements:
        return determinations, basis

    result = dict(determinations)
    named_in_c: Dict[str, str] = {}
    conflicted: Set[str] = set()
    for bags, determination in statements:
        for tag in bags:
            if tag in named_in_c and named_in_c[tag] != determination:
                merged = _combine(named_in_c[tag], determination) or _combine(
                    determination, named_in_c[tag]
                )
                if merged is None:
                    conflicted.add(tag)
                    continue
                determination = merged
            named_in_c[tag] = determination

    for tag, determination in named_in_c.items():
        if tag in named_in_b:
            merged = _combine(result[tag], determination)
            if merged is None:
                conflicted.add(tag)
                continue
            result[tag] = merged
        else:
            # Section B spoke of "the items" as a whole; Section C names the bag.
            result[tag] = determination

    unnamed = {d for bags, d in statements if not bags}
    rest = [t for t in tags if t not in named_in_c]
    if unnamed and rest:
        if len(unnamed) > 1:
            first, second = sorted(unnamed)
            single = _combine(first, second) or _combine(second, first)
        else:
            single = next(iter(unnamed))
        for tag in rest:
            merged = _combine(result[tag], single) if single else None
            if merged is None:
                conflicted.add(tag)
            else:
                result[tag] = merged

    # Section B stated a result for the certificate's material that, once
    # Section C has been applied, no bag carries any more: Section C gave every
    # bag a different result, so the source contradicts itself.
    stated_by_b = set(determinations.values()) - {PENDING, MIXED}
    for lost in stated_by_b - set(result.values()):
        overridden = [
            tag
            for tag in tags
            if determinations[tag] == lost
            and result[tag] != lost
            and _combine(lost, result[tag]) != result[tag]
        ]
        conflicted.update(overridden)

    for tag in conflicted:
        result[tag] = MIXED
    changed = result != determinations
    if MIXED in result.values():
        return result, "unsplit"
    return result, ("section_c" if changed else basis)


def section_c_text(record: Dict) -> str:
    """The Section C text of a transformed record (stored as a small JSON object)."""
    value = record.get("other_matters")
    if isinstance(value, str) and value.strip().startswith("{"):
        try:
            value = json.loads(value).get("other_matters")
        except json.JSONDecodeError:
            pass
    return value if isinstance(value, str) else ""
