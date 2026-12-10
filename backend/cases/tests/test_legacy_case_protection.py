"""Cases imported from the old system: who may delete them, and what the API shows.

Legacy cases hold the only copy of certificates the old system issued, so only
maintainers may delete them, through the API or the Django admin. App cases
keep their usual rules.
"""

import pytest
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory

from cases.admin import CaseAdmin
from cases.models import Case
from common.tests.factories import CaseFactory, Priority3FormFactory, SuperuserFactory

pytestmark = pytest.mark.django_db


def _legacy_case():
    case = CaseFactory(is_legacy=True)
    Priority3FormFactory(
        case=case, phase=Case.PhaseChoices.COMPLETE, legacy_certificate_number="1001"
    )
    return case


def _maintainer():
    user = SuperuserFactory()
    user.is_maintainer = True
    user.save(update_fields=["is_maintainer"])
    return user


class TestApiDelete:
    def test_admin_who_is_not_a_maintainer_cannot_delete_a_legacy_case(
        self, admin_client
    ):
        case = _legacy_case()

        response = admin_client.delete(f"/api/v1/cases/{case.pk}")

        assert response.status_code == 403
        assert Case.all_objects.filter(pk=case.pk).exists()

    def test_finance_cannot_delete_a_legacy_case(self, finance_client):
        case = _legacy_case()

        response = finance_client.delete(f"/api/v1/cases/{case.pk}")

        assert response.status_code == 403
        assert Case.all_objects.filter(pk=case.pk).exists()

    def test_maintainer_can_delete_a_legacy_case(self, api_client):
        case = _legacy_case()
        api_client.force_authenticate(user=_maintainer())

        response = api_client.delete(f"/api/v1/cases/{case.pk}")

        assert response.status_code == 204
        assert not Case.all_objects.filter(pk=case.pk).exists()

    def test_app_cases_keep_the_usual_rule(self, admin_client):
        case = CaseFactory()

        response = admin_client.delete(f"/api/v1/cases/{case.pk}")

        assert response.status_code == 204


class TestAdminDelete:
    def _admin(self, user):
        from django.contrib import admin as django_admin

        request = RequestFactory().get("/admin/")
        request.user = user
        return CaseAdmin(Case, django_admin.site), request

    def test_non_maintainer_has_no_delete_permission_on_a_legacy_case(self):
        model_admin, request = self._admin(SuperuserFactory())
        legacy, app_case = _legacy_case(), CaseFactory()

        assert model_admin.has_delete_permission(request, legacy) is False
        assert model_admin.has_delete_permission(request, app_case) is True

    def test_bulk_delete_refuses_a_selection_with_legacy_cases(self):
        model_admin, request = self._admin(SuperuserFactory())
        legacy = _legacy_case()

        with pytest.raises(PermissionDenied):
            model_admin.delete_queryset(request, Case.all_objects.filter(pk=legacy.pk))
        assert Case.all_objects.filter(pk=legacy.pk).exists()

    def test_maintainer_may_delete_in_the_admin(self):
        model_admin, request = self._admin(_maintainer())

        assert model_admin.has_delete_permission(request, _legacy_case()) is True


class TestApiShowsLegacyFlag:
    def test_list_and_detail_include_is_legacy(self, admin_client):
        legacy, app_case = _legacy_case(), CaseFactory()

        listed = admin_client.get("/api/v1/cases/list?limit=100").json()["results"]
        flags = {row["id"]: row["is_legacy"] for row in listed}
        detail = admin_client.get(f"/api/v1/cases/{legacy.pk}").json()

        assert flags[legacy.pk] is True
        assert flags[app_case.pk] is False
        assert detail["is_legacy"] is True

    def test_is_legacy_cannot_be_changed_through_the_api(self, admin_client):
        case = CaseFactory()

        admin_client.patch(
            f"/api/v1/cases/{case.pk}", {"is_legacy": True}, format="json"
        )

        case.refresh_from_db()
        assert case.is_legacy is False
