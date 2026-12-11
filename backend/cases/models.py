from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models

from common.models import AuditModel, SystemSettings
from common.practice import IS_PRACTICE_HELP as _IS_PRACTICE_HELP
from common.practice import RealManager, practice_owner_field


class Case(AuditModel):
    """
    A case / request for determination, containing multiple baggies.
    Renamed from Submission for domain clarity.
    """

    # potentially add status like paid/cancelled/delivered

    # ETL tracking
    legacy_id = models.CharField(
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        help_text="Original row_id from ETL processing for cannabis data import",
    )

    # Officers
    approved_botanist = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="botanist_cases",
        help_text="The approved botanist handling this case",
    )
    finance_officer = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="finance_cases",
        help_text="The finance officer handling this case",
    )
    requesting_officer = models.ForeignKey(
        "police.PoliceOfficer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cases_requested",
        help_text="The original officer requesting the case",
    )
    submitting_officer = models.ForeignKey(
        "police.PoliceOfficer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cases_made",
        help_text="The officer submitting on behalf of requesting officer",
    )

    station = models.ForeignKey(
        "police.PoliceStation",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="case_involvement",
        help_text="The station this case is for",
    )

    # Certificate print options. New cases take their values from the system
    # defaults (SystemSettings); these model defaults match the initial ones.
    print_conveying_station = models.BooleanField(
        default=True,
        help_text="Print the conveying officer's station on the certificate",
    )
    print_requesting_station = models.BooleanField(
        default=True,
        help_text="Print the requesting officer's station on the certificate",
    )
    print_requesting_rank = models.BooleanField(
        default=False,
        help_text=(
            "Print the requesting officer's recorded rank instead of "
            '"Sworn Officer" on the certificate'
        ),
    )

    # Case details
    case_number = models.CharField(
        max_length=50,
        unique=True,
        blank=True,
        help_text="Unique case identifier (can be empty for drafts)",
    )
    received = models.DateTimeField(
        help_text="When the submission was received",
    )

    # Defendants (many-to-many since multiple defendants can be in one case)
    defendants = models.ManyToManyField(
        "defendants.Defendant",
        related_name="cases",
        blank=True,
        help_text="Defendants involved in this case",
    )

    # Canonical workflow phase enumeration. A case no longer stores a single
    # phase; the workflow phase lives on each Priority 3 form and the case
    # presents a derived status (see derived_status). This enum is reused by
    # Priority3Form.phase and CasePhaseHistory.
    class PhaseChoices(models.TextChoices):
        ASSESSMENT = "assessment", "Assessment"
        UNSIGNED_GENERATION = "unsigned_generation", "Certificates"
        BATCHING = "batching", "Batching"
        IN_BATCH = "in_batch", "In Batch"
        COMPLETE = "complete", "Complete"

    internal_comments = models.TextField(
        blank=True,
        null=True,
        verbose_name="Internal Comments",
        help_text="Any internal comments not showing on certificate",
    )

    # Legacy flag — ETL-imported historical cases that predate the current
    # workflow. These are in the Complete phase and have no certificates or
    # batches; they exist for reference and reporting only.
    is_legacy = models.BooleanField(
        default=False,
        help_text="True for ETL-imported historical cases that predate the current workflow.",
    )

    is_practice = models.BooleanField(default=False, help_text=_IS_PRACTICE_HELP)
    practice_owner = practice_owner_field("practice_cases")

    # Tracks the user who last actioned (moved/edited) the case
    last_actioned_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="last_actioned_cases",
        help_text="User who last performed a workflow action on this case",
    )

    # Default manager hides practice rows; all_objects reaches every row.
    objects = RealManager()
    all_objects = models.Manager()

    @property
    def bag_count(self):
        """Total drug bags across all of this case's forms."""
        return DrugBag.objects.filter(form__case=self).count()

    @property
    def derived_status(self):
        """Read-only status aggregated from this case's forms.

        Complete when the case has forms and every form is complete; otherwise
        the least-advanced phase among the non-complete forms; assessment when
        the case has no forms yet.
        """
        from .services.workflow_service import WorkflowService

        forms = list(self.forms.all())
        if not forms:
            return Case.PhaseChoices.ASSESSMENT
        phases = [form.phase for form in forms]
        if all(phase == Case.PhaseChoices.COMPLETE for phase in phases):
            return Case.PhaseChoices.COMPLETE
        order = WorkflowService.get_phase_order()
        non_complete = [
            phase for phase in phases if phase != Case.PhaseChoices.COMPLETE
        ]
        return min(non_complete, key=order.index)

    @property
    def cannabis_present(self):
        """Check if any bag on any of this case's forms contains cannabis."""
        return DrugBag.objects.filter(
            form__case=self,
            assessment__determination__icontains="cannabis",
        ).exists()

    @property
    def bags_received(self):
        """Count of bags received across all of this case's forms."""
        return self.bag_count

    @property
    def total_plants(self):
        """Total plant specimens across all bags (count of bags)."""
        return self.bag_count

    def __str__(self):
        return f"Case {self.case_number}"

    class Meta:
        verbose_name = "Case"
        verbose_name_plural = "Cases"
        ordering = ["-received"]
        db_table = "submissions_case"


class Priority3Form(AuditModel):
    """A single Priority 3 police form within a case.

    A case contains one or more Priority 3 forms. Each form owns its own scanned
    image and its own drug bags (at most five, enforced in the service layer) and
    produces exactly one certificate. The workflow phase lives on the form
    because the form is the unit of work and its certificate is the unit of
    batching.
    """

    # The maximum number of drug bags a single Priority 3 form may hold.
    MAX_BAGS = 5

    case = models.ForeignKey(
        Case,
        on_delete=models.CASCADE,
        related_name="forms",
        help_text="The case this Priority 3 form belongs to",
    )

    scanned_image = models.FileField(
        upload_to="priority3_forms/",
        blank=True,
        null=True,
        verbose_name="Scanned Priority 3 Form",
        help_text="Scanned Priority 3 form image for this form only",
    )

    security_movement_envelope = models.CharField(
        max_length=20,
        blank=True,
        verbose_name="Security Movement Envelope",
        help_text="Security Movement Envelope number for this form's bags",
    )

    phase = models.CharField(
        max_length=30,
        choices=Case.PhaseChoices.choices,
        default=Case.PhaseChoices.ASSESSMENT,
        help_text="Current phase of this form's workflow",
    )

    # Workflow timestamps
    certificates_generated_at = models.DateTimeField(blank=True, null=True)
    completed_at = models.DateTimeField(blank=True, null=True)

    # Per-form Section C "other matters" notes for the certificate
    additional_notes = models.TextField(
        blank=True,
        null=True,
        verbose_name="Section C Notes",
        help_text="Per-form Section C 'other matters' content for this form's certificate",
    )

    # Identity of the certificate this form was imported from. Legacy forms have
    # no Certificate row (the app's R-number sequence is not shared), so the old
    # system's number and date live here. Not unique: a legacy certificate with
    # more than five bags is split across several forms. Blank on forms made in
    # the app.
    legacy_certificate_number = models.CharField(
        max_length=20,
        blank=True,
        db_index=True,
        verbose_name="Legacy Certificate Number",
        help_text="Certificate number from the old system, for imported forms only",
    )
    legacy_certified_date = models.DateField(
        blank=True,
        null=True,
        verbose_name="Legacy Certification Date",
        help_text="Date the old system certified this form, for imported forms only",
    )

    # Certificate readiness — set by the user after reviewing the generated cert
    marked_ready = models.BooleanField(
        default=False,
        help_text="Whether this form's certificate has been reviewed and marked ready for batching",
    )

    # Tracks the user who last actioned (moved/edited) this form
    last_actioned_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="last_actioned_forms",
        help_text="User who last performed a workflow action on this form",
    )

    is_practice = models.BooleanField(default=False, help_text=_IS_PRACTICE_HELP)
    practice_owner = practice_owner_field("practice_forms")

    objects = RealManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"Priority 3 Form {self.pk} - {self.case.case_number}"

    class Meta:
        verbose_name = "Priority 3 Form"
        verbose_name_plural = "Priority 3 Forms"
        ordering = ["case", "id"]
        db_table = "submissions_priority3form"


class CasePhaseHistory(AuditModel):
    """Track all phase transitions for audit trail"""

    submission = models.ForeignKey(
        Case,
        on_delete=models.CASCADE,
        related_name="phase_history",
        help_text="The case this history entry belongs to",
    )

    form = models.ForeignKey(
        Priority3Form,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="phase_history",
        help_text="The Priority 3 form this history entry belongs to, if any",
    )

    from_phase = models.CharField(
        max_length=30,
        choices=Case.PhaseChoices.choices,
        help_text="Phase the case was in before this transition",
    )

    to_phase = models.CharField(
        max_length=30,
        choices=Case.PhaseChoices.choices,
        help_text="Phase the case moved to",
    )

    action = models.CharField(
        max_length=20,
        choices=[
            ("advance", "Advanced"),
            ("repair", "Repaired"),
        ],
        help_text="Type of action that caused this transition",
    )

    user = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        related_name="case_phase_actions",
        help_text="User who performed this action",
    )

    timestamp = models.DateTimeField(
        auto_now_add=True,
        help_text="When this transition occurred",
    )

    def __str__(self):
        user_text = self.user.get_full_name() if self.user else "System"
        return f"{self.submission.case_number}: {user_text} advanced from {self.get_from_phase_display()} to {self.get_to_phase_display()}"

    class Meta:
        verbose_name = "Phase History Entry"
        verbose_name_plural = "Phase History Entries"
        ordering = ["-timestamp"]
        db_table = "submissions_casephasehistory"
        indexes = [
            models.Index(fields=["submission", "-timestamp"]),
        ]


class DrugBag(AuditModel):
    """
    A bag received from police potentially containing cannabis
    """

    form = models.ForeignKey(
        Priority3Form,
        on_delete=models.CASCADE,
        related_name="bags",
        help_text="The Priority 3 form this bag belongs to",
    )

    class ContentType(models.TextChoices):
        PLANT = "plant", "plant"
        PLANT_MATERIAL = "plant_material", "plant material"
        CUTTING = "cutting", "cutting"
        STALK = "stalk", "stalk"
        STEM = "stem", "stem"
        SEED = "seed", "seed"
        SEED_MATERIAL = "seed_material", "seed material"
        UNKNOWN_SEED = "unknown_seed", "unknown seed"
        SEEDLING = "seedling", "seedling"
        HEAD = "head", "head"
        ROOTBALL = "rootball", "rootball"
        POPPY = "poppy", "poppy"
        POPPY_PLANT = "poppy_plant", "poppy plant"
        POPPY_CAPSULE = "poppy_capsule", "poppy capsule"
        POPPY_HEAD = "poppy_head", "poppy head"
        POPPY_SEED = "poppy_seed", "poppy seed"
        MUSHROOM = "mushroom", "mushroom"
        TABLET = "tablet", "tablet"
        UNKNOWN = "unknown", "unknown material"
        UNSURE = "unsure", "unsure"

    content_type = models.CharField(
        choices=ContentType.choices,
        max_length=20,
        default=ContentType.PLANT,
    )

    # Bag identification
    seal_tag_numbers = models.CharField(
        max_length=100,
        verbose_name="Original Tag Number",
        help_text="Original Drug Movement Bag tag number",
    )
    new_seal_tag_numbers = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        verbose_name="New Tag Number",
        help_text="New Drug Movement Bag tag number (if resealed)",
    )
    property_reference = models.CharField(
        blank=True,
        null=True,
        max_length=20,
        verbose_name="Property Reference",
        help_text="Police property reference number",
    )

    # Weight measurements (optional - data shows some reference to weight)
    gross_weight = models.DecimalField(
        max_digits=8,
        decimal_places=3,
        blank=True,
        null=True,
        help_text="Total weight including bag/container (grams)",
    )
    net_weight = models.DecimalField(
        max_digits=8,
        decimal_places=3,
        blank=True,
        null=True,
        help_text="Weight of specimens only (grams)",
    )

    contains_female_plants = models.BooleanField(
        default=False,
        help_text="Whether this bag contains female plants (marked by botanist during examination)",
    )

    @property
    def security_movement_envelope(self):
        """Get the envelope number from the parent Priority 3 form."""
        return self.form.security_movement_envelope

    def _would_exceed_form_bag_cap(self):
        """Return True when attaching this bag would push its form past the cap.

        Counts the other bags already attached to the destination form,
        excluding this bag when it is being updated in place, so editing an
        existing bag or moving one between forms is judged against the
        destination form only.
        """
        if self.form_id is None:
            return False
        # all_objects so the cap counts practice siblings too — a practice form
        # is still capped at five bags.
        siblings = DrugBag.all_objects.filter(form_id=self.form_id)
        if self.pk is not None:
            siblings = siblings.exclude(pk=self.pk)
        return siblings.count() >= Priority3Form.MAX_BAGS

    def clean(self):
        """Reject a bag that would take its form beyond the five-bag limit."""
        super().clean()
        if self._would_exceed_form_bag_cap():
            raise ValidationError(
                {
                    "form": (
                        f"A Priority 3 form may hold at most "
                        f"{Priority3Form.MAX_BAGS} drug bags."
                    )
                }
            )

    def save(self, *args, **kwargs):
        # Defensive backstop enforcing the five-bag cap on every write path,
        # including the admin and shell, not just the service layer.
        if self._would_exceed_form_bag_cap():
            raise ValidationError(
                f"A Priority 3 form may hold at most {Priority3Form.MAX_BAGS} "
                f"drug bags."
            )
        super().save(*args, **kwargs)

    is_practice = models.BooleanField(default=False, help_text=_IS_PRACTICE_HELP)
    practice_owner = practice_owner_field("practice_bags")

    objects = RealManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"Bag {self.seal_tag_numbers} - {self.form.case.case_number}"

    class Meta:
        verbose_name = "Drug Bag"
        verbose_name_plural = "Drug Bags"


class BotanicalAssessment(AuditModel):
    """
    Botanical assessment results for each drug bag
    """

    drug_bag = models.OneToOneField(
        DrugBag,
        on_delete=models.CASCADE,
        related_name="assessment",
        help_text="The drug bag being assessed",
    )

    class DeterminationChoices(models.TextChoices):
        PENDING = "pending", "Pending Assessment"
        # Cannabis identifications
        CANNABIS_SATIVA = "cannabis_sativa", "Cannabis sativa"
        CANNABIS_INDICA = "cannabis_indica", "Cannabis indica"
        CANNABIS_HYBRID = "cannabis_hybrid", "Cannabis (hybrid)"
        MIXED = "mixed", "Mixed"  # Mixed cannabis cases from data
        # Non-cannabis botanical identifications
        PAPAVER_SOMNIFERUM = "papaver_somniferum", "Papaver somniferum"  # Opium poppy
        # Assessment outcomes
        DEGRADED = "degraded", "Too degraded and could not be identified"
        NOT_CANNABIS = "not_cannabis", "Not Cannabis"
        UNIDENTIFIABLE = (
            "unidentifiable",
            "Unidentifiable",
        )  # From data: cases where ID wasn't possible
        INCONCLUSIVE = "inconclusive", "Inconclusive"  # unsure/not enough sample etc

    determination = models.CharField(
        max_length=50,  # Increased to accommodate "papaver_somniferum" and future additions
        choices=DeterminationChoices.choices,
        blank=True,
        null=True,
        help_text="Botanical determination result",
    )

    assessment_date = models.DateTimeField(
        blank=True,
        null=True,
        help_text="Date and time when the botanical assessment was performed",
    )

    botanist_notes = models.TextField(
        blank=True,
        null=True,
        help_text="Detailed notes from botanical assessment",
    )

    @property
    def is_cannabis(self):
        """Check if determination is any type of cannabis"""
        cannabis_types = [
            self.DeterminationChoices.CANNABIS_SATIVA,
            self.DeterminationChoices.CANNABIS_INDICA,
            self.DeterminationChoices.CANNABIS_HYBRID,
            self.DeterminationChoices.MIXED,  # Mixed cannabis cases
        ]
        return self.determination in cannabis_types

    @property
    def is_controlled_substance(self):
        """Check if determination is any controlled substance (cannabis or poppy)"""
        controlled_substances = [
            self.DeterminationChoices.CANNABIS_SATIVA,
            self.DeterminationChoices.CANNABIS_INDICA,
            self.DeterminationChoices.CANNABIS_HYBRID,
            self.DeterminationChoices.MIXED,
            self.DeterminationChoices.PAPAVER_SOMNIFERUM,  # Opium poppy
        ]
        return self.determination in controlled_substances

    is_practice = models.BooleanField(default=False, help_text=_IS_PRACTICE_HELP)
    practice_owner = practice_owner_field("practice_assessments")

    objects = RealManager()
    all_objects = models.Manager()

    def __str__(self):
        determination = (
            self.get_determination_display() if self.determination else "Not assessed"
        )
        return f"{self.drug_bag} - {determination}"

    class Meta:
        verbose_name = "Botanical Assessment"
        verbose_name_plural = "Botanical Assessments"


class Certificate(AuditModel):
    """Generated certificate for a single Priority 3 form's drug bags."""

    form = models.OneToOneField(
        Priority3Form,
        on_delete=models.CASCADE,
        related_name="certificate",
        help_text="The Priority 3 form this certificate is generated for",
    )

    # Batching unit — a certificate belongs to at most one batch
    batch = models.ForeignKey(
        "submissions.Batch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="certificates",
        help_text="The batch this certificate has been included in, if any",
    )

    certificate_number = models.CharField(
        max_length=50,
        unique=True,
        blank=True,  # Will be auto-generated
        help_text="Auto-generated certificate number (e.g., R1, R2, R15)",
    )

    # Date the certificate was certified (rendered on the PDF)
    certified_date = models.DateField(
        null=True,
        blank=True,
        help_text="Date the certificate was certified, shown on the PDF",
    )

    # Section C content for this specific certificate (per-certificate notes)
    additional_notes = models.TextField(
        blank=True,
        null=True,
        help_text="Section C 'other matters' notes shown on this certificate",
    )

    # What the PDF printed when it was generated, so a later change to the
    # wording, an officer or a print option can flag it as out of date.
    wording_version = models.PositiveSmallIntegerField(
        default=1,
        help_text="Version of the certificate wording the PDF was generated with",
    )
    printed_conveying_officer = models.TextField(
        blank=True,
        null=True,
        help_text="Conveying officer text as printed on the PDF",
    )
    printed_requesting_officer = models.TextField(
        blank=True,
        null=True,
        help_text="Requesting officer text as printed on the PDF",
    )
    # A hash of everything the PDF printed. Empty for certificates made before
    # it was recorded (including migrated ones), which are never flagged.
    printed_fingerprint = models.CharField(
        max_length=64,
        blank=True,
        null=True,
        help_text="Hash of the printed content, to spot later changes",
    )

    pdf_generating = models.BooleanField(
        default=False,
        help_text="Whether PDF is currently being generated",
    )

    # Final certificate PDF (single deliverable — no separate signed version)
    pdf_file = models.FileField(
        upload_to="certificates/",
        blank=True,
        null=True,
        help_text="Generated certificate PDF",
    )
    pdf_size = models.PositiveIntegerField(
        default=0,
        help_text="Size of the certificate PDF in bytes",
    )

    @property
    def case(self):
        """The case that owns this certificate's form."""
        return self.form.case

    @property
    def bags(self):
        """The drug bags covered by this certificate (its form's bags)."""
        return self.form.bags

    @property
    def is_batch_eligible(self):
        """Whether this certificate can be added to a batch.

        Three conditions must all hold:

        1. It is not already in a batch.
        2. Its own form is in the Batching phase. A form at In Batch or Complete
           has already been through batching and cannot be advanced again —
           offering it would fail partway with a phase transition error.
        3. Every form on the case has reached Batching or beyond, so a case is
           only ever batched once all of its forms are ready.
        """
        if self.batch_id is not None:
            return False

        if self.form.phase != Case.PhaseChoices.BATCHING:
            return False

        # All forms on the case must be at batching or later
        non_batching_forms = self.form.case.forms.exclude(
            phase__in=[
                Case.PhaseChoices.BATCHING,
                Case.PhaseChoices.IN_BATCH,
                Case.PhaseChoices.COMPLETE,
            ]
        ).exists()
        return not non_batching_forms

    def save(self, *args, **kwargs):
        """Auto-generate certificate number on creation using R{counter} format.

        Uses the SystemSettings counter to produce sequential gap-free numbers
        (R1, R2, R3...). Existing certificates that still have the old CRT
        format get reassigned a new R-number on next save (e.g., regenerate).
        """
        # Stamp practice ownership before the numbering guard, since save() runs
        # before the pre_save signal that stamps the other models.
        if self.pk is None and not self.is_practice:
            from common.practice import current

            ctx = current()
            if ctx and ctx.in_practice:
                self.is_practice = True
                if self.practice_owner_id is None:
                    self.practice_owner_id = ctx.user_id
        # Practice certificates carry a per-user PRACTICE- number and must never
        # draw from the live counter, which would leave a permanent gap in the
        # real R-number sequence.
        if self.is_practice:
            if not self.certificate_number:
                from .services.practice_service import PracticeService

                self.certificate_number = PracticeService.next_certificate_number(
                    self.practice_owner
                )
            super().save(*args, **kwargs)
            return
        if not self.certificate_number or not self.certificate_number.startswith("R"):
            from common.models import SystemSettings

            settings_obj = SystemSettings.load()
            self.certificate_number = settings_obj.get_next_certificate_number()
        super().save(*args, **kwargs)

    is_practice = models.BooleanField(default=False, help_text=_IS_PRACTICE_HELP)
    practice_owner = practice_owner_field("practice_certificates")

    objects = RealManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"Certificate {self.certificate_number} - {self.form.case.case_number}"

    class Meta:
        verbose_name = "Certificate"
        verbose_name_plural = "Certificates"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["batch", "-created_at"]),
            models.Index(fields=["certificate_number"]),
        ]


class Batch(AuditModel):
    """A batch groups one or more completed-unsigned cases for cost tallying
    and document packaging. Replaces the per-case invoice workflow."""

    batch_number = models.CharField(
        max_length=50,
        unique=True,
        blank=True,  # Auto-generated on creation
        help_text="Auto-generated batch number (e.g., BATCH2025-001)",
    )

    # Snapshot of the rates current at batch creation time
    cert_rate = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Certificate rate captured at batch time",
    )
    bag_rate = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Bag identification rate captured at batch time",
    )
    tax_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Tax percentage captured at batch time",
    )

    # Denormalised tallies for fast sorting/listing
    certificate_count = models.PositiveIntegerField(
        default=0,
        help_text="Total certificates across all cases in the batch",
    )
    bag_count = models.PositiveIntegerField(
        default=0,
        help_text="Total drug bags across all cases in the batch",
    )

    # Computed money (using the snapshot rates)
    cert_cost = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    bag_cost = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    subtotal = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    tax_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    total = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    certificate_number_range = models.TextField(
        blank=True,
        help_text="Comma-separated certificate numbers for the batch",
    )

    # Invoice raised on Oracle — entered later on the Batches page; unique.
    # When set, the batch's cases are marked complete.
    invoice_raised_number = models.CharField(
        max_length=50,
        null=True,
        blank=True,
        unique=True,
        help_text="Unique Oracle invoice-raised number; completing the cases",
    )
    invoice_raised_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the invoice-raised number was recorded",
    )

    # Downloadable package (certificates + cost summary)
    zip_file = models.FileField(
        upload_to="batches/",
        blank=True,
        null=True,
        help_text="Generated ZIP package of certificates and cost summary",
    )
    zip_size = models.PositiveIntegerField(default=0)

    created_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_batches",
        help_text="User who created the batch",
    )

    is_practice = models.BooleanField(default=False, help_text=_IS_PRACTICE_HELP)
    practice_owner = practice_owner_field("practice_batches")

    objects = RealManager()
    all_objects = models.Manager()

    def save(self, *args, **kwargs):
        """Auto-generate batch number on creation."""
        # Stamp practice ownership before the numbering guard (save runs before
        # the pre_save stamping signal).
        if self.pk is None and not self.is_practice:
            from common.practice import current

            ctx = current()
            if ctx and ctx.in_practice:
                self.is_practice = True
                if self.practice_owner_id is None:
                    self.practice_owner_id = ctx.user_id
        # Practice batches get a per-user PRACTICE- number and must never advance
        # the live batch counter.
        if self.is_practice:
            if not self.batch_number:
                from .services.practice_service import PracticeService

                self.batch_number = PracticeService.next_batch_number(
                    self.practice_owner
                )
            super().save(*args, **kwargs)
            return
        if not self.batch_number:
            settings_obj = SystemSettings.load()
            self.batch_number = settings_obj.get_next_batch_number()
        super().save(*args, **kwargs)

    @property
    def is_invoiced(self):
        """Whether an invoice-raised number has been recorded."""
        return bool(self.invoice_raised_number)

    def __str__(self):
        return f"Batch {self.batch_number} ({self.certificate_count} certs)"

    class Meta:
        verbose_name = "Batch"
        verbose_name_plural = "Batches"
        ordering = ["-created_at"]
        db_table = "submissions_batch"
        indexes = [
            models.Index(fields=["-created_at"]),
            models.Index(fields=["batch_number"]),
        ]


class CaseDraft(AuditModel):
    """Stores serialised wizard state for draft persistence. One per user."""

    user = models.OneToOneField(
        "users.User",
        on_delete=models.CASCADE,
        related_name="case_draft",
    )
    data = models.JSONField(default=dict)
    current_step = models.IntegerField(default=0)

    class Meta:
        verbose_name = "Case Draft"
        verbose_name_plural = "Case Drafts"
        db_table = "submissions_casedraft"

    def __str__(self) -> str:
        return f"Draft for {self.user}"


# Backward-compatible aliases for the rename transition
Submission = Case
SubmissionDraft = CaseDraft
SubmissionPhaseHistory = CasePhaseHistory


class SectionCTemplate(AuditModel):
    """Reusable template for Section C 'Other Matters' certificate notes.

    Templates are system-wide (shared across all users) and support
    {{variable}} placeholders that the frontend resolves against case data.
    """

    name = models.CharField(
        max_length=100,
        unique=True,
        help_text="Short label shown in the template picker dropdown",
    )
    content = models.TextField(
        help_text="Template text with optional {{variable}} placeholders",
    )

    class Meta:
        verbose_name = "Section C Template"
        verbose_name_plural = "Section C Templates"
        ordering = ["name"]

    def __str__(self):
        return self.name


class LegacySourceRecord(models.Model):
    """One row of the old system's certificate table, kept exactly as imported.

    The legacy import turns each row into a case, forms, bags and results. This
    record keeps the original row next to what the import made of it, so any
    mistake found after go-live can be traced to its source and corrected
    without the old database. ``source_row`` is the row as read from the Access
    table (dates in ISO form); ``transformed`` is the standardised record the
    loader used. The row's forms carry the same ``legacy_certificate_number``.
    """

    certificate_number = models.CharField(
        max_length=20,
        unique=True,
        help_text="Certificate Number of the source row (its key in the old system)",
    )
    source_table = models.CharField(
        max_length=100,
        default="Cannabis2000.mdb: Cannabis",
        help_text="Where the row came from",
    )
    source_row = models.JSONField(
        help_text="The source row exactly as read from the old system",
    )
    transformed = models.JSONField(
        help_text="The standardised record the import loaded from this row",
    )
    # Kept when its case is deleted in the app, so the source is never lost.
    case = models.ForeignKey(
        Case,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="legacy_source_records",
        help_text="The legacy case this row was imported into",
    )
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Legacy Source Record"
        verbose_name_plural = "Legacy Source Records"
        ordering = ["case", "certificate_number"]
        db_table = "submissions_legacysourcerecord"

    def __str__(self):
        return f"Legacy certificate {self.certificate_number}"

    @property
    def forms(self):
        """The forms created from this row (more than one when over five bags)."""
        return Priority3Form.all_objects.filter(
            case=self.case, legacy_certificate_number=self.certificate_number
        )


class LegacyImportBundle(models.Model):
    """An uploaded bundle of the old system's records for the legacy import.

    Holds the old system's table, which contains personal data, so it is kept
    in the database rather than file storage: it is never given a URL and is
    read only by the import. Delete it once the import is finished.
    """

    content = models.BinaryField(editable=False)
    filename = models.CharField(max_length=255)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    summary = models.JSONField(
        default=dict, help_text="Rows, files and build time read from the bundle"
    )
    uploaded_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        related_name="legacy_import_bundles",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Legacy Import Bundle"
        verbose_name_plural = "Legacy Import Bundles"
        ordering = ["-uploaded_at"]
        db_table = "submissions_legacyimportbundle"

    def __str__(self):
        return f"{self.filename} ({self.sha256[:12]})"


class LegacyImportRun(models.Model):
    """One run of a legacy import task started from the Settings page."""

    class Action(models.TextChoices):
        DRY_RUN = "dry_run", "Dry run"
        IMPORT = "import", "Import"
        RECONCILE = "reconcile", "Reconcile"
        UNDO = "undo", "Undo import"

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        PROBLEMS = "problems", "Finished with problems"
        FAILED = "failed", "Failed"

    action = models.CharField(max_length=20, choices=Action.choices)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.RUNNING
    )
    started_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        related_name="legacy_import_runs",
    )
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    bundle_sha256 = models.CharField(max_length=64, blank=True)
    summary = models.JSONField(default=dict, help_text="Counts and headline results")
    report = models.JSONField(default=dict, help_text="Full results, e.g. every check")
    log = models.TextField(blank=True)
    error = models.TextField(blank=True)

    class Meta:
        verbose_name = "Legacy Import Run"
        verbose_name_plural = "Legacy Import Runs"
        ordering = ["-started_at"]
        db_table = "submissions_legacyimportrun"

    def __str__(self):
        return f"{self.get_action_display()} {self.started_at:%Y-%m-%d %H:%M} ({self.status})"
