from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.views import defaults
from wagtail.models import Site
from wagtail.views import serve

from .seo import canonical_host_redirect


def default_homepage(request):
    """Prefer the published Czech homepage at the site's bare URL."""
    if redirect := canonical_host_redirect(request):
        return redirect
    site = Site.find_for_request(request)
    if site:
        czech_home = site.root_page.get_translations(inclusive=True).live().filter(
            locale__language_code="cs",
        ).first()
        if czech_home and (url := czech_home.get_url(request=request)) and url != request.path:
            query = request.META.get("QUERY_STRING")
            return HttpResponseRedirect(f"{url}?{query}" if query else url)
    return serve(request, "")


def analytics_privacy(request):
    return render(request, "analytics_privacy.html")


def server_error(request):
    try:
        return render(request, "500.html", {"error_layout": "base.html"}, status=500)
    except Exception:
        # The CMS or the shared layout may itself be the source of the error.
        return defaults.server_error(request)
