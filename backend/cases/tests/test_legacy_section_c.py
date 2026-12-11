"""Results the old certificates recorded in Section C, and the tag and bag rules
that the final copy of the Access table needed.

The wording follows real certificates; tags, names and numbers are made up.
"""

from etl.run_transform import stated_quantity
from etl.transform.bags import build_bags, determine_bags, match_tag, tag_cell_types
from etl.transform.domains.tag_numbers.logic import restore_dropped_prefixes
from etl.transform.section_c import apply_section_c, classify_note_sentence

SEALED_ONLY = (
    "The plants were sealed in new drug movement bags, tag numbers N1001, N1002. "
    "These bags were handed over to Unsworn Officer ELFORD who was present during "
    "the examination"
)
IDENTIFIED = (
    "I identified the items as Cannabis sativa. The plants were sealed in new drug "
    "movement bags, tag numbers N1001, N1002. These bags were handed over to "
    "Unsworn Officer ELFORD who was present during the examination"
)


def record(
    narrative, section_c, tags=("T10001", "T10002"), new_tags=("N1001", "N1002"), **row
):
    return {
        "tag_numbers": list(tags),
        "description": ["plant"],
        "result": {
            "processing_notes": {"original_text": narrative},
            "new_tag_numbers": list(new_tags),
        },
        "other_matters": section_c,
        "source_row": {"Other Matters": section_c, **row},
    }


def results(rec):
    out = build_bags(rec)
    return {b["tag"]: b["determination"] for b in out["bags"]}, out["result_basis"]


class TestSectionCSentences:
    def test_reads_the_results_botanists_wrote(self):
        cases = {
            "Bag T1 was too degraded to identify.": "degraded",
            "All bags were too degraded, cannot identify.": "degraded",
            "Bag T1 contained root ball only, cannot identify.": "inconclusive",
            "Bag T1 not identified as Cannabis sativa.": "not_cannabis",
            "Bag T1 - not cannabis seeds.": "not_cannabis",
            "Bag T1 contained insufficient material, probably not Cannabis.": "inconclusive",
            "Uncertain, possibly not Cannabis.": "inconclusive",
            "Bag T1 can't confirm identification.": "inconclusive",
            "I can not confirm that the seeds are cannabis.": "inconclusive",
            "These seeds are not Cannabis but are probably rose seeds.": "not_cannabis",
            "Bags T1 and T2 contained capsules and seed of Papaver Species.": "not_cannabis",
            "T1 decayed beyond recognition.": "degraded",
            "Tag T1 is possibly Cannabis Sativa but requires testing.": "inconclusive",
        }
        for sentence, expected in cases.items():
            assert classify_note_sentence(sentence) == expected, sentence

    def test_ignores_descriptions_and_packaging(self):
        for sentence in (
            "Bag T1 contained female plants.",
            "Subsamples placed into Security Movement Envelope W1234567.",
            "The sample was largely decomposed but sufficient for identification.",
            "Cannot discern the number of plants.",
            "Bag T1 contained 12 packets, 1 not Cannabis (seeds deltoid).",
            "Bag T1 contains 11 small bags of cannabis seeds and 2 bags of poppy seeds.",
        ):
            assert classify_note_sentence(sentence) is None, sentence


class TestSectionCWithSectionB:
    def test_section_c_supplies_the_only_result(self):
        dets, basis = results(
            record(SEALED_ONLY, "All bags were too degraded to identify.")
        )
        assert dets == {"T10001": "degraded", "T10002": "degraded"}
        assert basis == "section_c"

    def test_named_bag_overrides_the_general_identification(self):
        dets, _ = results(
            record(IDENTIFIED, "Bag T10002 was too degraded to identify.")
        )
        assert dets == {"T10001": "cannabis_sativa", "T10002": "degraded"}

    def test_bag_named_by_its_new_tag_or_a_mistyped_tag(self):
        narrative = IDENTIFIED.replace("N1001, N1002", "T117149, T117150")
        by_new, _ = results(
            record(
                narrative,
                "Bag number 117150 insufficient cannot identify.",
                new_tags=("T117149", "T117150"),
            )
        )
        assert by_new["T10002"] == "inconclusive"
        typo, _ = results(
            record(IDENTIFIED, "Bag TT10002 was too degraded to identify.")
        )
        assert typo["T10002"] == "degraded"

    def test_tag_named_on_the_line_carries_to_the_next_sentence(self):
        note = "Bag T10002 contained root ball and stem only.  Unable to identify."
        dets, _ = results(record(IDENTIFIED, note))
        assert dets == {"T10001": "cannabis_sativa", "T10002": "inconclusive"}

    def test_contradiction_is_marked_mixed_for_a_person(self):
        dets, basis = results(
            record(IDENTIFIED, "1 root ball only, unable to identify.")
        )
        assert set(dets.values()) == {"mixed"}
        assert basis == "unsplit"

    def test_section_c_may_narrow_an_inconclusive_section_b(self):
        narrative = "I was unable to identify the seed as Cannabis sativa."
        dets, _ = results(
            record(
                narrative,
                "These seeds are NOT Cannabis sativa.",
                tags=("T10001",),
                new_tags=(),
            )
        )
        assert dets == {"T10001": "not_cannabis"}

    def test_statement_about_other_bags_changes_nothing(self):
        determinations = {"T10001": "cannabis_sativa"}
        out, basis = apply_section_c(
            determinations,
            "certificate",
            set(),
            "T99999 contained rotting material identified as Cannabis.",
            {},
        )
        assert out == determinations and basis == "certificate"


class TestSectionB:
    def test_except_leaves_the_bag_to_section_c(self):
        narrative = (
            "I identified the plants as Cannabis sativa except T10002. " + SEALED_ONLY
        )
        dets, _ = results(record(narrative, "Bag T10002 was too degraded to identify."))
        assert dets == {"T10001": "cannabis_sativa", "T10002": "degraded"}

    def test_unable_then_not_cannabis_is_not_cannabis(self):
        narrative = "I am unable to identify these seeds. They are not Cannabis sativa or papaver."
        dets, _, _ = determine_bags(narrative, ["T10001"])
        assert dets == {"T10001": "not_cannabis"}

    def test_two_results_in_one_sentence(self):
        narrative = (
            "I identified the seeds as Cannabis sativa, and the plant material as Papaver "
            "somniferum. The seeds and plants were resealed in new drug movement bags, tag "
            "numbers N1001 and N1002, respectively."
        )
        dets, _ = results(record(narrative, ""))
        assert set(dets.values()) == {"cannabis_sativa", "not_cannabis"}

    def test_mistyped_tag_in_the_narrative_is_matched(self):
        assert match_tag("W400516", ["W0040516", "W0040517"]) == "W0040516"
        assert match_tag("T999", ["T10001"]) is None

    def test_sealing_sentence_places_the_material(self):
        narrative = (
            "I identified the plants as Cannabis sativa. I was unable to identify the root "
            "balls. The plants were resealed in new drug movement bags, tag numbers N1001 "
            "and N1002, and the root balls were resealed in a new drug movement bag, tag "
            "number N1003, and all were handed over."
        )
        rec = record(
            narrative, "", tags=("T1", "T2", "T3"), new_tags=("N1001", "N1002", "N1003")
        )
        dets, _ = results(rec)
        assert dets == {
            "T1": "cannabis_sativa",
            "T2": "cannabis_sativa",
            "T3": "inconclusive",
        }

    def test_sentence_about_an_unlisted_bag_does_not_spread(self):
        narrative = (
            "I was unable to identify the root and stem material in bag number T55555. "
            "I identified the plant material in the remaining bags as Cannabis sativa."
        )
        dets, _, _ = determine_bags(narrative, ["T10001", "T10002"])
        assert dets == {"T10001": "cannabis_sativa", "T10002": "cannabis_sativa"}


class TestIdentificationSentences:
    def test_identification_that_runs_on_into_the_resealing(self):
        narrative = (
            "I identified the plants in bags T10001, T10002 as Cannabis sativa and "
            "resealed them in new movement bags, tag numbers N1001, N1002. The "
            "material in bag number T10003 could not be identified as it had rotted."
        )
        dets, _, _ = determine_bags(narrative, ["T10001", "T10002", "T10003"])
        assert dets == {
            "T10001": "cannabis_sativa",
            "T10002": "cannabis_sativa",
            "T10003": "degraded",
        }

    def test_identity_undetermined_is_inconclusive(self):
        narrative = (
            "I identified the items tagged T10001 as Cannabis sativa. The items "
            "tagged as T10002 were stems only and their identity was undetermined."
        )
        dets, _, _ = determine_bags(narrative, ["T10001", "T10002"])
        assert dets == {"T10001": "cannabis_sativa", "T10002": "inconclusive"}


class TestTagsAndBags:
    def test_bare_number_in_a_prefixed_list_regains_its_prefix(self):
        assert restore_dropped_prefixes("T31941, T31942, 31943, T31944") == (
            "T31941, T31942, T31943, T31944"
        )
        assert restore_dropped_prefixes("661864, 661865") == "661864, 661865"

    def test_bags_examined_but_not_listed_are_added(self):
        note = (
            "I received two other sealed drug movement bags to identify, tag numbers "
            "T20001 & T20002. I was unable to identify the plant material inside as the "
            "specimens had degraded too far. These were resealed in new drug movement "
            "bags, tag numbers N2001 & N2002."
        )
        out = build_bags(record(IDENTIFIED, note))
        bags = {b["tag"]: (b["determination"], b["new_tag"]) for b in out["bags"]}
        assert bags["T20001"] == ("degraded", "N2001")
        assert bags["T20002"] == ("degraded", "N2002")
        assert bags["T10001"][0] == "cannabis_sativa"

    def test_tag_cell_says_which_bag_held_what(self):
        cell = "T10001 and T10002, containing a quantity of plants, and T10003,"
        assert tag_cell_types(cell, ["T10001", "T10002", "T10003"]) == {
            "T10001": "plant",
            "T10002": "plant",
        }

    def test_stated_quantity(self):
        assert stated_quantity("thirty eight") == 38
        assert stated_quantity("7") == 7
        assert stated_quantity("fiive") is None
