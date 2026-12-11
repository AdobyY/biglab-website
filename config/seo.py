from html import unescape
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.contrib.sitemaps.views import sitemap as render_sitemap
from django.db.models import Q
from django.http import HttpResponse, HttpResponsePermanentRedirect
from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.text import Truncator
from django.views.decorators.http import require_safe
from wagtail.models import Page, Site


def site_origin(request):
    site = Site.find_for_request(request)
    if site and settings.SEO_USE_WAGTAIL_SITE_ORIGIN:
        return site.root_url
    return request.build_absolute_uri("/").rstrip("/")


def canonical_host_redirect(request):
    if not settings.SEO_USE_WAGTAIL_SITE_ORIGIN or request.method not in {"GET", "HEAD"}:
        return None
    origin = site_origin(request)
    if request.get_host().lower() != urlsplit(origin).netloc.lower():
        return HttpResponsePermanentRedirect(origin + request.get_full_path())
    return None


class PublicSitemap(Sitemap):
    def __init__(self, request):
        self.request = request
        self.origin = urlsplit(site_origin(request))

    def get_protocol(self, protocol=None):
        return self.origin.scheme

    def get_domain(self, site=None):
        return self.origin.netloc

    def items(self):
        site = Site.find_for_request(self.request)
        if site is None:
            return []
        branches = Q(pk__in=[])
        for root in site.root_page.get_translations(inclusive=True).live().public():
            branches |= Page.objects.descendant_of_q(root, inclusive=True)
        pages = Page.objects.filter(branches, alias_of__isnull=True).live().public().order_by("path").specific()
        return [
            (path, page.last_published_at)
            for page in pages
            if hasattr(page, "indexable_paths")
            for path in page.indexable_paths(self.request).values()
        ]

    def location(self, item):
        return item[0]

    def lastmod(self, item):
        return item[1]


@require_safe
def sitemap(request):
    return render_sitemap(request, {"public": PublicSitemap(request)})


@require_safe
def robots(request):
    return HttpResponse(
        "User-agent: *\n"
        "Disallow: /admin/\n"
        "Disallow: /django-admin/\n"
        "Disallow: /videos/editor-preview/\n"
        f"Sitemap: {site_origin(request)}{reverse('sitemap')}\n",
        content_type="text/plain; charset=utf-8",
    )


def page_metadata(request, page, collection_name, collection_section):
    if not request or not page or not page.live or page.alias_of_id or getattr(request, "is_preview", False):
        return {}
    if not hasattr(page, "indexable_paths") or page.get_view_restrictions().exists():
        return {}
    path = page.indexable_paths(request).get(collection_name)
    if not path:
        return {}

    origin = site_origin(request)
    canonical = origin + path
    alternates = {page.locale.language_code: canonical}
    for translation in page.get_translations().live().public().filter(alias_of__isnull=True).select_related("locale").specific():
        if translated_path := translation.indexable_paths(request).get(collection_name):
            alternates[translation.locale.language_code] = origin + translated_path

    if collection_section is not None:
        description = collection_section.value.get("intro", "")
    else:
        description = page.search_description or getattr(page, "hero_summary", "") or page.intro
    description = unescape(strip_tags(str(description).replace("><", "> <")))
    return {
        "canonical": canonical,
        "alternates": alternates,
        "description": Truncator(" ".join(description.split())).chars(160),
    }
