"""Imported cases that need a person to set bag results: the list filter and the
old certificate record shown with each imported form."""

import pytest

from cases.models import Case, LegacySourceRecord
from common.tests.factories import (
    BotanicalAssessmentFactory,
    CaseFactory,
    DrugBagFactory,
    Priority3FormFactory,
)

pytestmark = pytest.mark.django_db


def _legacy_case(determination, cert="1001"):
    case = CaseFactory(is_legacy=True)
    form = Priority3FormFactory(
        case=case, phase=Case.PhaseChoices.COMPLETE, legacy_certificate_number=cert
    )
    bag = DrugBagFactory(form=form)
    BotanicalAssessmentFactory(drug_bag=bag, determination=determination)
    LegacySourceRecord.objects.create(
        certificate_number=cert,
        source_row={
            "Certificate Number": cert,
            "Result": "I identified the plant as Cannabis sativa.",
            "Other Matters": "Rootball only, unable to identify.",
            "Comments": "",
        },
        transformed={},
        case=case,
    )
    return case, form


class TestNeedsReviewFilter:
    def test_lists_only_imported_cases_with_mixed_or_pending_bags(self, admin_client):
        mixed, _ = _legacy_case("mixed", "1001")
        pending, _ = _legacy_case("pending", "1002")
        settled, _ = _legacy_case("cannabis_sativa", "1003")

        for query in ("phase=needs_review", "needs_review=true"):
            rows = admin_client.get(f"/api/v1/cases/list?{query}&limit=50").json()[
                "results"
            ]
            assert {r["id"] for r in rows} == {mixed.pk, pending.pk}


class TestOldCertificateRecord:
    def test_form_includes_the_access_row(self, admin_client):
        case, form = _legacy_case("mixed")

        detail = admin_client.get(f"/api/v1/cases/{case.pk}").json()
        fields = {f["label"]: f["value"] for f in detail["forms"][0]["legacy_source"]}

        assert fields["Result"] == "I identified the plant as Cannabis sativa."
        assert fields["Other Matters"] == "Rootball only, unable to identify."
        assert "Comments" not in fields  # blank columns are left out

    def test_app_forms_have_none(self, admin_client):
        case = CaseFactory()
        Priority3FormFactory(case=case)

        detail = admin_client.get(f"/api/v1/cases/{case.pk}").json()

        assert detail["forms"][0]["legacy_source"] is None

    def test_admin_can_set_the_result_of_a_bag_needing_review(self, admin_client):
        case, form = _legacy_case("mixed")
        assessment = form.bags.first().assessment

        response = admin_client.patch(
            f"/api/v1/cases/assessments/{assessment.pk}",
            {"determination": "inconclusive"},
            format="json",
        )

        assert response.status_code in (200, 202), response.content
        assessment.refresh_from_db()
        assert assessment.determination == "inconclusive"
