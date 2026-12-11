from django.db.models.functions import Length
from rest_framework.generics import ListAPIView

from users.permissions import HasAppAccess

from ..models import LegacySourceRecord
from ..serializers import LegacySourceRecordSerializer


class CaseLegacySourceView(ListAPIView):
    """
    GET: The old system rows an imported case was made from, in certificate
    order. Empty for cases created in the app.
    """

    permission_classes = [HasAppAccess]
    serializer_class = LegacySourceRecordSerializer
    pagination_class = None

    def get_queryset(self):
        # Certificate numbers are numeric text, so shorter numbers sort first.
        return LegacySourceRecord.objects.filter(case_id=self.kwargs["pk"]).order_by(
            Length("certificate_number"), "certificate_number"
        )
