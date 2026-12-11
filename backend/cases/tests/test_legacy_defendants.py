"""Re-reading legacy defendant cells that mark surnames with capitals."""

from etl.transform.defendants import repair_defendants


def _names(people):
    return [(p["given_names"], p["last_name"]) for p in people]


class TestRepairDefendants:
    def test_surname_of_several_words(self):
        parsed = [
            {"given_names": "", "last_name": "Van Der Hoeven"},
            {"given_names": "Alexander", "last_name": "Peter"},
        ]
        out = repair_defendants(parsed, "VAN DER HOEVEN, Peter Alexander")
        assert _names(out) == [("Peter Alexander", "Van Der Hoeven")]

    def test_second_person_without_a_separator(self):
        parsed = [
            {"given_names": "Fiona Harding", "last_name": "Biris"},
            {"given_names": "Thomas", "last_name": "Desmond"},
        ]
        out = repair_defendants(parsed, "BIRIS, Fiona HARDING, Desmond Thomas")
        assert _names(out) == [("Fiona", "Biris"), ("Desmond Thomas", "Harding")]

    def test_shared_surname(self):
        parsed = [{"given_names": "Shelly Denelle & Mark", "last_name": "Oborne"}]
        out = repair_defendants(parsed, "OBORNE, Shelly Denelle & Mark")
        assert _names(out) == [("Shelly Denelle", "Oborne"), ("Mark", "Oborne")]

    def test_given_names_written_first(self):
        parsed = [{"given_names": "Arthur Bowman", "last_name": "John"}]
        out = repair_defendants(parsed, "John Arthur BOWMAN")
        assert _names(out) == [("John Arthur", "Bowman")]

    def test_capitalised_given_name_is_not_a_new_person(self):
        parsed = [{"given_names": "Howard George", "last_name": "Poi"}]
        assert repair_defendants(parsed, "POI Howard GEORGE") == parsed

    def test_initials_stay_in_capitals(self):
        parsed = [{"given_names": "K.j.", "last_name": "Lynch"}]
        assert _names(repair_defendants(parsed, "LYNCH, K.J.")) == [("K.J.", "Lynch")]

    def test_all_capitals_cells_are_left_alone(self):
        parsed = [
            {"given_names": "Mark", "last_name": "Jose"},
            {"given_names": "Glenn", "last_name": "Jose"},
        ]
        cell = "JOSE MARK, JOSE GLENN and PREZWANSKI JAMES"
        assert repair_defendants(parsed, cell) == parsed

    def test_placeholder_cells_stay_empty(self):
        assert repair_defendants("[]", "INQ CONT") == []
