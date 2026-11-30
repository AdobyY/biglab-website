from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.urls import include, path
from django.contrib import admin

from wagtail.admin import urls as wagtailadmin_urls
from wagtail import urls as wagtail_urls
from wagtail.documents import urls as wagtaildocs_urls
from wagtail.views import serve

from .views import default_homepage

handler500 = "config.views.server_error"

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("admin/", include(wagtailadmin_urls)),
    path("documents/", include(wagtaildocs_urls)),
    path("", default_homepage, name="default_homepage"),
    path("en/", serve, {"path": ""}, name="english_homepage"),
]

if getattr(settings, "SERVE_PUBLIC_IMAGE_RENDITIONS", False):
    from .public_images import public_image

    urlpatterns.append(path("media/images/<path:filename>", public_image))


if settings.DEBUG:
    from django.conf.urls.static import static
    from django.contrib.staticfiles.urls import staticfiles_urlpatterns

    # Serve static and media files from development server
    urlpatterns += staticfiles_urlpatterns()
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

urlpatterns += i18n_patterns(
    # Wagtail resolves translated page trees using Django's active locale.
    path("", include(wagtail_urls)),
    prefix_default_language=False,
)
