"""Per-bag content types and results for one legacy certificate.

The legacy table records one description and one result narrative for the whole
certificate. The application records a content type and a determination for
each bag. This module derives the per-bag values from the narrative where it
names the bags, and says so when it could not.

The result is a list of bags, each with ``tag``, ``content_type``,
``determination`` and ``basis``. ``basis`` states how the determination was
reached so the import report can list the certificates a person should check:

``certificate``    one result for the whole certificate
``named_bags``     every bag is named in the narrative
``named_and_rest`` some bags are named, the others take the one unnamed result
``section_c``      Section C ("Other Matters") supplied or refined the result
                   (see ``section_c.py``)
``unsplit``        the texts give different results but not for which bags, or
                   contradict each other; every bag carries the legacy value
                   ``mixed`` so a person checks it
"""

import re
from typing import Any, Dict, List, Optional, Tuple

CANNABIS = "cannabis_sativa"
NOT_CANNABIS = "not_cannabis"
DEGRADED = "degraded"
INCONCLUSIVE = "inconclusive"
MIXED = "mixed"
PENDING = "pending"

TAG_EXPRESSION = re.compile(r"([A-Z]{1,3})(\d{3,})((?:[-/]\d+)*)")
SUFFIX = re.compile(r"([-/])(\d+)")

NEGATIVE_CANNABIS = re.compile(
    r"not (?:be )?cannabis|found not to be|did not contain cannabis|"
    r"not a species of (?:the genus )?cannabis"
)
UNABLE = re.compile(
    r"\b(?:unable|inable|unabe)\b|not able|could not|cannot|insufficient|"
    r"\btoo (?:\w+ )?\w+ to (?:be )?identif|not suitable for identification|"
    r"\bidentity (?:was|is|were) undetermined"
)
DETERIORATED = re.compile(r"decompos|deteriorat|decay|degrad|rotten|rotted|mould|mold")
NOT_CANNABIS_SPECIES = re.compile(
    r"papaver|poppy|catha|khat|psilocybe|malvaceae|not a species"
)
POSITIVE_CANNABIS = re.compile(
    r"identified|confirm|observed|contained|was cannabis|were cannabis|"
    r"are cannabis|is cannabis|as cannabis"
)
IDENTIFICATION = re.compile(
    r"\bidentif|\bunable\b|\binable\b|\bunabe\b|could not|not a species|"
    r"consistent with|not able|cannot|cannabis|insufficient|found not|"
    r"papaver|poppy|catha|khat|psilocybe|malvaceae|probably|appear|undetermined"
)
OWN_VERB = re.compile(
    r"identif|\bunable\b|\binable\b|could not|cannot|not able|confirm|found|appear"
)
SEALING = re.compile(r"resealed|subsample|handed over|sealed into|sealed in ")

NOUN_TO_CONTENT_TYPE: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"plant material|leaf|leaves|loose green"), "plant_material"),
    (re.compile(r"seedling"), "seedling"),
    (re.compile(r"root ?ball|root/|crown|plant bases|roots"), "rootball"),
    (re.compile(r"stalk"), "stalk"),
    (re.compile(r"\bstems?\b"), "stem"),
    (re.compile(r"cutting|striking"), "cutting"),
    (re.compile(r"\bseeds?\b"), "seed"),
    (re.compile(r"mushroom"), "mushroom"),
    (re.compile(r"\bplants?\b"), "plant"),
]


def expand_tags(text: str) -> List[str]:
    """Every tag named in ``text``, expanding ranges such as ``T53140-45``.

    ``T53951-2-3`` is T53951, T53952, T53953. ``T53948/50`` is T53948 and
    T53950. A range written with a hyphen includes every tag between.
    """
    tags: List[str] = []
    for match in TAG_EXPRESSION.finditer(text):
        prefix, digits, suffixes = match.groups()
        tags.append(f"{prefix.upper()}{digits}")
        current = digits
        for separator, tail in SUFFIX.findall(suffixes):
            end = (
                current[: len(current) - len(tail)] + tail
                if len(tail) <= len(current)
                else tail
            )
            if separator == "-" and int(end) > int(current):
                tags.extend(
                    f"{prefix.upper()}{number:0{len(current)}d}"
                    for number in range(int(current) + 1, int(end) + 1)
                )
            else:
                tags.append(f"{prefix.upper()}{end}")
            current = end
    return tags


def split_sentences(text: str) -> List[str]:
    protected = re.sub(r"\bnos?\.", "no", text, flags=re.IGNORECASE)
    parts = re.split(r"(?<=[.;])\s*(?=[A-Z])", protected.strip())
    return [part.strip() for part in parts if part.strip()]


def split_clauses(sentence: str) -> List[str]:
    """Split "... bag T1 as X and the ... bag T2 as Y" into its two clauses.

    Only done when every clause names its own bags and has its own verb, so a
    list such as "seeds and plants in bags T1 and T2" is never cut and
    "unable to identify the plants in bag T1 as X and the plants in bag T2 as Y"
    keeps its single "unable".
    """
    parts = re.split(r",?\s+and\s+(?=the\s)", sentence)
    if (
        len(parts) > 1
        and all(expand_tags(part) for part in parts)
        and all(OWN_VERB.search(part.lower()) for part in parts)
    ):
        return parts
    return [sentence]


def classify_sentence(sentence: str) -> Optional[str]:
    """The determination a single identification sentence states, or None."""
    lowered = sentence.lower()
    if NEGATIVE_CANNABIS.search(lowered):
        return NOT_CANNABIS
    if UNABLE.search(lowered):
        return DEGRADED if DETERIORATED.search(lowered) else INCONCLUSIVE
    if NOT_CANNABIS_SPECIES.search(lowered):
        return NOT_CANNABIS
    if "cannabis" in lowered and POSITIVE_CANNABIS.search(lowered):
        return CANNABIS
    return None


# "I identified the plants in bags T1, T2 as Cannabis sativa and resealed them
# in ..." or "..., which was resealed in ...": the identification comes first.
SEALING_TAIL = re.compile(
    r",?\s+(?:and (?:were |was )?resealed|which (?:was|were) resealed)\b.*$",
    re.IGNORECASE,
)


def identification_sentences(narrative: str) -> List[str]:
    sentences = []
    for sentence in split_sentences(narrative):
        head = SEALING_TAIL.sub("", sentence)
        if head != sentence and re.search(r"\bidentified\b", head, re.IGNORECASE):
            sentence = head
        lowered = sentence.lower()
        if SEALING.search(lowered) and not UNABLE.search(lowered):
            continue
        if IDENTIFICATION.search(lowered):
            sentences.append(sentence)
    return sentences


def content_type_for_noun(sentence: str) -> Optional[str]:
    lowered = sentence.lower()
    for pattern, content_type in NOUN_TO_CONTENT_TYPE:
        if pattern.search(lowered):
            return content_type
    return None


# Two results stated for the same material where one narrows the other: "unable
# to identify these seeds. They are not Cannabis sativa" is not cannabis.
NARROWED = {
    frozenset({INCONCLUSIVE, NOT_CANNABIS}): NOT_CANNABIS,
    frozenset({INCONCLUSIVE, DEGRADED}): DEGRADED,
}


def _zeros_out(tag: str) -> str:
    return re.sub(r"[^1-9]", "", tag)


def match_tag(named: str, tags: List[str]) -> Optional[str]:
    """The certificate bag a tag in the text refers to, allowing for typing slips.

    An exact match first; then the one bag with the same digits (a different or
    doubled prefix, "WW001604363" for W001604363); then the one bag whose digits
    match once zeros are ignored ("W400516" for W0040516).
    """
    if named in tags:
        return named
    for key in (lambda t: re.sub(r"\D", "", t).lstrip("0"), _zeros_out):
        candidates = [tag for tag in tags if key(tag) == key(named)]
        if len(candidates) == 1:
            return candidates[0]
    return None


def nouns_in(text: str) -> List[str]:
    """Content types named in ``text``, in the order they appear."""
    lowered = text.lower()
    found: List[Tuple[int, str]] = []
    taken: List[Tuple[int, int]] = []
    for pattern, content_type in NOUN_TO_CONTENT_TYPE:
        for match in pattern.finditer(lowered):
            span = match.span()
            if any(s < span[1] and span[0] < e for s, e in taken):
                continue
            taken.append(span)
            found.append((span[0], content_type))
    ordered: List[str] = []
    for _, content_type in sorted(found):
        if content_type not in ordered:
            ordered.append(content_type)
    return ordered


def bags_by_noun(
    narrative: str, new_to_original: Dict[str, str]
) -> Dict[str, List[str]]:
    """Which original bags held which material, from the sealing sentences.

    "The plants were resealed in bags N1 and N2, and the root balls were
    resealed in bag N3" puts the root balls in the bag resealed as N3.
    "The plants, seedlings and seeds were resealed in N1, N2 and N3,
    respectively" pairs them in order.
    """
    result: Dict[str, List[str]] = {}
    for sentence in split_sentences(narrative):
        if "sealed" not in sentence.lower():
            continue
        for clause in re.split(r",?\s+and\s+(?=the\s)", sentence):
            originals = [
                new_to_original[t] for t in expand_tags(clause) if t in new_to_original
            ]
            if not originals:
                continue
            nouns = nouns_in(re.split(r"sealed", clause, maxsplit=1)[0])
            if "respectively" in clause.lower() and len(nouns) == len(originals):
                for noun, original in zip(nouns, originals):
                    result.setdefault(noun, []).append(original)
            elif len(nouns) == 1:
                result.setdefault(nouns[0], []).extend(originals)
    return result


def determine_bags(
    narrative: str, tags: List[str], new_to_original: Optional[Dict[str, str]] = None
) -> Tuple[Dict[str, str], str, Dict[str, str]]:
    """Return ``(determination by tag, basis, content type by tag for named bags)``."""
    sentences = [
        clause
        for sentence in identification_sentences(narrative)
        for clause in split_clauses(sentence)
    ]
    classified = []
    for sentence in sentences:
        # "I identified the seeds as Cannabis sativa, and the plant material as
        # Papaver somniferum" states two results; read each part.
        # Only when the first part identifies something: in "I was unable to
        # identify X as A and the Y as B" the "unable" covers both.
        parts = re.split(r",?\s+and\s+(?=the\s)", sentence)
        part_results = [(p, classify_sentence(p)) for p in parts]
        positive_start = re.search(
            r"\bidentified\b", parts[0].lower()
        ) and not UNABLE.search(parts[0].lower())
        if len(parts) > 1 and positive_start and all(c for _, c in part_results):
            classified.extend(part_results)
            continue
        result = classify_sentence(sentence)
        if result is None:
            continue
        classified.append((sentence, result))
        # "one leaf, which I identified as Cannabis sativa, as well as seedlings
        # I was unable to identify" also states a cannabis result.
        if result != CANNABIS and re.search(
            r"\b(?:i )?identified (?:\w+ ){0,3}as cannabis", sentence.lower()
        ):
            classified.append((sentence, CANNABIS))
    # When no sentence names a bag on this certificate, a sentence that names
    # some other bag ("unable to identify the root material in bag T9, which
    # is not listed") says nothing about the listed ones.
    names_listed_bag = any(
        match_tag(t, tags) for s, _ in classified for t in expand_tags(s)
    )
    if not names_listed_bag:
        about_listed = [(s, c) for s, c in classified if not expand_tags(s)]
        if about_listed:
            classified = about_listed
    if not classified:
        return {tag: PENDING for tag in tags}, "certificate", {}

    classes = {c for _, c in classified}
    if (
        len(classes) == 2
        and frozenset(classes) in NARROWED
        and not any(expand_tags(s) for s, _ in classified)
    ):
        classes = {NARROWED[frozenset(classes)]}
    if len(classes) == 1:
        only = classes.pop()
        return {tag: only for tag in tags}, "certificate", {}

    named: Dict[str, str] = {}
    named_types: Dict[str, str] = {}
    unnamed: List[Tuple[str, str]] = []
    unmatched: Dict[str, int] = {}
    for sentence, determination in classified:
        mentioned = expand_tags(sentence)
        found = [hit for hit in (match_tag(t, tags) for t in mentioned) if hit]
        if not found:
            unnamed.append((sentence, determination))
            continue
        missing = len(dict.fromkeys(mentioned)) - len(dict.fromkeys(found))
        if missing:
            unmatched[determination] = unmatched.get(determination, 0) + missing
        noun_type = content_type_for_noun(sentence)
        for tag in found:
            if tag in named and named[tag] != determination:
                return {tag: MIXED for tag in tags}, "unsplit", {}
            named[tag] = determination
            if noun_type:
                named_types[tag] = noun_type

    rest = [tag for tag in tags if tag not in named]
    # A tag the text names that matches no bag, when exactly as many bags are
    # left unnamed and all such tags share one result, is one of those bags.
    if (
        rest
        and len(unmatched) == 1
        and sum(unmatched.values()) == len(rest)
        and not unnamed
    ):
        only = next(iter(unmatched))
        named.update({tag: only for tag in rest})
        rest = []

    if not rest:
        return named, "named_bags", named_types
    unnamed_classes = {d for _, d in unnamed}
    if named and len(unnamed_classes) == 1:
        rest_result = next(iter(unnamed_classes))
        # "I identified the plant material in the remaining bags" also says
        # what the remaining bags held.
        if len(unnamed) == 1 and re.search(r"\bremaining\b", unnamed[0][0], re.I):
            rest_type = content_type_for_noun(unnamed[0][0])
            if rest_type:
                for tag in rest:
                    named_types.setdefault(tag, rest_type)
        return (
            {tag: named.get(tag, rest_result) for tag in tags},
            "named_and_rest",
            named_types,
        )

    # The sealing sentences may say which bag held the material a sentence names.
    by_noun = bags_by_noun(narrative, new_to_original or {})
    resolved = dict(named)
    # "plants" and "plant material" are used for the same material across the
    # identification and sealing sentences when only one of them appears.
    for one, other in (("plant", "plant_material"), ("plant_material", "plant")):
        if one in by_noun and other not in by_noun:
            by_noun[other] = by_noun[one]
    for sentence, determination in unnamed:
        bags = [b for noun in nouns_in(sentence) for b in by_noun.get(noun, [])]
        for tag in bags:
            if resolved.get(tag, determination) != determination:
                return {t: MIXED for t in tags}, "unsplit", {}
            resolved[tag] = determination
    if len(resolved) == len(tags):
        return resolved, "named_bags", named_types
    return {tag: MIXED for tag in tags}, "unsplit", {}


def tag_cell_types(cell: str, tags: List[str]) -> Dict[str, str]:
    """Content types the Tag Number cell gives for particular bags.

    Early certificates wrote "T1 and T2, containing a quantity of plants, and
    T3" when the description named the material of T3 only. A bag described
    with one kind of material takes that type; one described with several is
    left to the other rules.
    """
    found: Dict[str, str] = {}
    pending: List[str] = []
    for part in re.split(r",", cell or ""):
        part = part.strip()
        if not part:
            continue
        nouns = nouns_in(part) if re.search(r"\bcontaining\b", part, re.I) else []
        named = [match_tag(t, tags) for t in expand_tags(part.upper())]
        pending.extend(t for t in named if t)
        if nouns:
            if len(nouns) == 1:
                for tag in pending:
                    found[tag] = nouns[0]
            pending = []
        elif re.fullmatch(r"(?:and\s+)?each", part, re.I):
            pending = []
    return found


def assign_content_types(
    description: List[str],
    tags: List[str],
    named_types: Dict[str, str],
    fallback_type: Optional[str] = None,
    cell_types: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """A content type for each bag.

    One described type applies to every bag. Where several are described and the
    narrative names which bag holds which, those bags take the named type and the
    rest take the remaining type when only one is left. Otherwise the bag is
    ``unsure``: the source does not say, and guessing would invent a fact.
    """
    described = [d for d in description if d] or ["unknown"]
    unique = list(dict.fromkeys(described))
    # A vague word in the description ("roots", "pot") must not hide the one
    # concrete type it sits beside.
    concrete = [t for t in unique if t not in ("unsure", "unknown")]
    if concrete:
        unique = concrete
    elif fallback_type:
        unique = [fallback_type]
    if cell_types:
        # The tag cell says which bags held other material; the rest hold what
        # the description names.
        rest_type = unique[0] if len(unique) == 1 else None
        leftover = [t for t in unique if t not in set(cell_types.values())]
        if rest_type is None and len(leftover) == 1:
            rest_type = leftover[0]
        return {
            tag: cell_types.get(tag) or named_types.get(tag) or rest_type or "unsure"
            for tag in tags
        }
    if len(unique) == 1:
        return {tag: unique[0] for tag in tags}
    assigned = {tag: named_types[tag] for tag in tags if tag in named_types}
    leftover = [t for t in unique if t not in set(assigned.values())]
    result: Dict[str, str] = {}
    for tag in tags:
        if tag in assigned:
            result[tag] = assigned[tag]
        elif len(leftover) == 1:
            result[tag] = leftover[0]
        else:
            result[tag] = "unsure"
    return result


def pair_new_tags(
    tags: List[str], narrative: str, new_tags: List[str]
) -> Dict[str, str]:
    """Pair each original tag with the tag of the bag it was resealed into.

    The narrative lists new tags in the order of the original bags only when it
    describes one resealing per bag. Tags of subsample bags are not
    replacements, so they are set aside first. If the remaining count does not
    equal the number of original bags the pairing is not attempted: every new
    tag is still in the narrative stored with each bag.
    """
    subsample_tags = set()
    for sentence in split_sentences(narrative):
        if "subsample" in sentence.lower():
            subsample_tags.update(expand_tags(sentence))
    replacements = [
        tag for tag in dict.fromkeys(new_tags or []) if tag not in subsample_tags
    ]
    if len(replacements) != len(tags) or tags == ["UNKNOWN"]:
        return {}
    return dict(zip(tags, replacements))


# Bags the certificate says it examined that the Tag Number column does not
# list: "I received two other sealed drug movement bags to identify, tag numbers
# T1 & T2" (Section C) and "..., and one bag number T3 containing ..." (Description).
ADDITIONAL_BAGS = re.compile(
    r"\breceived (?:\w+ ){0,3}(?:other|additional|further) (?:sealed )?"
    r"(?:drug movement )?bags?\b[^.]*|\band one bag (?:number|no\.?)\s+[A-Z]{1,3}\d+",
    re.IGNORECASE,
)


def additional_bags(
    record: Dict[str, Any], tags: List[str]
) -> Tuple[List[str], Dict[str, str]]:
    """Examined bags missing from the Tag Number column, and their new tags.

    A new tag is paired only when the same text reseals exactly as many bags
    ("These were resealed in new drug movement bags, tag numbers N1 & N2").
    """
    row = record.get("source_row") or {}
    extra: List[str] = []
    resealed: Dict[str, str] = {}
    for text in (
        str(row.get("Other Matters") or ""),
        str(row.get("Description") or ""),
    ):
        found: List[str] = []
        for match in ADDITIONAL_BAGS.finditer(text):
            for tag in expand_tags(match.group(0).upper()):
                if tag not in tags and not match_tag(tag, tags) and tag not in extra:
                    found.append(tag)
        if not found:
            continue
        extra.extend(found)
        new = [
            tag
            for sentence in split_sentences(text)
            if re.search(r"\bresealed\b", sentence, re.I)
            for tag in expand_tags(sentence.upper())
            if tag not in found and tag not in tags
        ]
        if len(new) == len(found):
            resealed.update(dict(zip(found, new)))
    return extra, resealed


def build_bags(record: Dict[str, Any]) -> Dict[str, Any]:
    """The bags for one certificate record, with how each result was reached."""
    listed: List[str] = list(dict.fromkeys(record.get("tag_numbers") or []))
    extra, extra_new = additional_bags(record, listed)
    tags = listed + extra
    result = record.get("result") or {}
    narrative = ((result.get("processing_notes") or {}).get("original_text")) or ""
    if not tags:
        tags = ["UNKNOWN"]
    # New tags pair with the listed bags; the extra bags take the ones their own
    # sentence gives.
    new_tags = pair_new_tags(
        listed or tags, narrative, result.get("new_tag_numbers") or []
    )
    new_tags.update(extra_new)
    new_to_original = {new: old for old, new in new_tags.items() if new != old}
    determinations, basis, named_types = determine_bags(
        narrative, tags, new_to_original
    )
    sentences = identification_sentences(narrative)

    # Botanists also recorded results in Section C ("Bag T1 was too degraded to
    # identify"); those statements refine or supply the Section B result.
    from .section_c import apply_section_c, section_c_text

    wanted = set(tags)
    named_in_b = set()
    excepted = set()
    for sentence in sentences:
        # "identified the plants as Cannabis sativa except WW1": WW1 is the
        # exception, not one of the identified bags.
        head, separator, tail = sentence.partition(" except")
        named_in_b.update(t for t in expand_tags(head) if t in wanted)
        if separator:
            excepted.update(t for t in expand_tags(tail) if t in wanted)
    named_in_b -= excepted
    for tag in excepted:
        # Section B gives no result for the excepted bag; Section C may.
        determinations[tag] = PENDING
    determinations, basis = apply_section_c(
        determinations,
        basis,
        named_in_b,
        section_c_text(record),
        new_to_original,
    )
    content_types = assign_content_types(
        record.get("description") or [],
        tags,
        named_types,
        content_type_for_noun(sentences[0]) if sentences else None,
        tag_cell_types(
            str((record.get("source_row") or {}).get("Tag Number") or ""), tags
        ),
    )
    bags = [
        {
            "tag": tag,
            # Later certificates record the bag's own tag as its "new" one;
            # that is not a reseal, so it is not stored twice.
            "new_tag": new_tags.get(tag) if new_tags.get(tag) != tag else None,
            "content_type": content_types[tag],
            "determination": determinations[tag],
            "narrative": narrative or None,
        }
        for tag in tags
    ]
    return {"bags": bags, "result_basis": basis}
