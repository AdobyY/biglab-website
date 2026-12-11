from django import template
from django.conf import settings
from django.urls import reverse


register = template.Library()


@register.simple_tag
def google_analytics():
    if settings.GOOGLE_ANALYTICS_MEASUREMENT_ID:
        return {
            "measurement_id": settings.GOOGLE_ANALYTICS_MEASUREMENT_ID,
            "privacy_url": settings.GOOGLE_ANALYTICS_PRIVACY_URL or reverse("analytics_privacy"),
        }
