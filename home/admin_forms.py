"""Small form helpers for editorial input, without changing publication rules."""
import re

from django import forms
from wagtail.admin.forms import WagtailAdminModelForm


class PublicationLinkField(forms.URLField):
    def to_python(self, value):
        value = (value or "").strip()
        match = re.fullmatch(r"(?:doi:\s*)?(10\.\d{4,9}/\S+)", value, flags=re.IGNORECASE)
        if match:
            value = "https://doi.org/" + match.group(1)
        return super().to_python(value)


class PublicationAdminForm(WagtailAdminModelForm):
    doi_or_url = PublicationLinkField(
        required=False,
        label="Publication URL or DOI",
        help_text="Enter a publication URL or a DOI such as 10.1234/example. DOI values are saved as https://doi.org/ links.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "research_topics" not in self.fields:
            return
        from .models import SciencePage

        field = self.fields["research_topics"]
        locale_id = self.instance.locale_id or self.instance.get_default_locale().pk
        field.queryset = SciencePage.topics_for_locale(locale_id)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("research_topics"):
            if not cleaned.get("research_summary"):
                self.add_error("research_summary", "Add a short summary for the selected research topics.")
            if not self.has_error("doi_or_url") and not cleaned.get("doi_or_url"):
                self.add_error("doi_or_url", "Add a publication URL or DOI for the selected research topics.")
        return cleaned


def contrast_ratio(first, second):
    def luminance(color):
        values = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in values]
        return sum(v * weight for v, weight in zip(linear, (0.2126, 0.7152, 0.0722)))
    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)
