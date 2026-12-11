from django.templatetags.static import static
from django.urls import path
from django.utils.html import format_html
from wagtail import hooks

from config.seo import canonical_host_redirect

from .newsletter.admin_views import (
    VIEW_SUBSCRIBERS_PERMISSION,
    NewsletterSubscribersPanel,
    NewsletterSubscribersView,
)


@hooks.register("before_serve_page")
def prefer_site_hostname(page, request, args, kwargs):
    return canonical_host_redirect(request)


@hooks.register("insert_global_admin_css")
def shared_brand_styles():
    return format_html('<link rel="stylesheet" href="{}">', static("css/admin-brand.css"))


@hooks.register("construct_homepage_panels")
def show_newsletter_subscribers(request, panels):
    if request.user.has_perm(VIEW_SUBSCRIBERS_PERMISSION):
        panels.append(NewsletterSubscribersPanel())


@hooks.register("register_admin_urls")
def register_newsletter_subscription_urls():
    return [
        path("newsletter/subscriptions/", NewsletterSubscribersView.as_view(), name="newsletter_subscriptions"),
        path(
            "newsletter/subscriptions/results/", NewsletterSubscribersView.as_view(results_only=True),
            name="newsletter_subscriptions_results",
        ),
    ]


@hooks.register("construct_page_action_menu")
def make_publish_the_primary_page_action(menu_items, request, context):
    """Use Publish as the split button's primary action when it is available."""
    publish_index = next(
        (
            index
            for index, item in enumerate(menu_items)
            if item.name == "action-publish"
        ),
        None,
    )

    if publish_index is not None:
        menu_items.insert(0, menu_items.pop(publish_index))
