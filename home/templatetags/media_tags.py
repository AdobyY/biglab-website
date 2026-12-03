from django import template
from django.urls import reverse

from home.video_views import can_preview_uploaded_video, can_watch_page

register = template.Library()


@register.simple_tag(takes_context=True)
def media_image(context, image, spec, controls=True, **attrs):
    """Render animated renditions directly, including legacy thumbnail callers."""
    if not image:
        return ''
    return image.get_rendition(spec).img_tag(attrs)


@register.simple_tag(takes_context=True)
def uploaded_video_source(context, video):
    request = context.get("request")
    if not request or not video:
        return ""
    if getattr(request, "is_preview", False) and can_preview_uploaded_video(request):
        return reverse("preview_uploaded_video", args=[video.pk])
    page = context.get("video_page") or context.get("page")
    if page and page.pk and can_watch_page(request, page):
        return reverse("watch_uploaded_video", args=[page.pk, video.pk])
    return ""
