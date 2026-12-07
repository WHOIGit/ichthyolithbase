from django.db import models


class LabelStudioProject(models.Model):
    """Label Studio project configuration mapped to a pipeline review stage."""

    class FlowKind(models.TextChoices):
        ROI_REVIEW = "roi_review", "ROI detection review"
        MASK_REVIEW = "mask_review", "Mask segmentation review"
        MORPHOTYPE_REVIEW = "morphotype_review", "Morphotype classification review"

    name = models.CharField(max_length=120)
    project_id = models.PositiveIntegerField(help_text="Numeric Label Studio project ID.")
    base_url = models.URLField(help_text="Base URL of the Label Studio server.")
    flow_kind = models.CharField(max_length=32, choices=FlowKind.choices)
    is_default = models.BooleanField(
        default=False, help_text="Pre-select this project when launching matching review flows."
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["flow_kind", "-is_default", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["base_url", "project_id"], name="ls_project_url_id_uniq"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} (#{self.project_id} · {self.get_flow_kind_display()})"

    @property
    def project_url(self) -> str:
        return f"{self.base_url.rstrip('/')}/projects/{self.project_id}/"
