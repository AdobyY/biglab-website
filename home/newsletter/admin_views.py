from django import forms
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.db.models import Count, Q
from django.utils.translation import gettext_lazy as _
from django_filters import ChoiceFilter
from wagtail.admin.filters import WagtailFilterSet
from wagtail.admin.ui.components import Component
from wagtail.admin.ui.tables import Column, DateColumn, Table
from wagtail.admin.views.generic.base import BaseListingView
from wagtail.models import Site

from .models import NewsletterSubscription


VIEW_SUBSCRIBERS_PERMISSION = "home.view_newslettersubscription"
PREFERENCE_LABELS = {"all": _("All news"), "publications": _("Publications only")}


def subscription_preference(subscription):
    return PREFERENCE_LABELS["publications" if subscription.publications_only else "all"]


def subscription_status_label(subscription):
    return subscription.status.label


def subscription_status_date(subscription):
    return subscription.unsubscribed_at or subscription.confirmed_at or subscription.confirmation_requested_at


def subscriptions_for_site(request):
    site = Site.find_for_request(request)
    return NewsletterSubscription.objects.filter(site=site) if site else NewsletterSubscription.objects.none()


class SubscriberStatusColumn(Column):
    cell_template_name = "home/newsletter/admin/status_cell.html"


def subscriber_columns(*, sortable=False):
    return [
        Column("email", label=_("Email address"), sort_key="email" if sortable else None),
        SubscriberStatusColumn("status", label=_("Status"), accessor=subscription_status_label),
        Column("preference", label=_("Newsletter preference"), accessor=subscription_preference),
        Column("language", label=_("Language"), accessor="get_language_display"),
        DateColumn("status_date", label=_("Status date"), accessor=subscription_status_date),
    ]


class SubscriberFilters(WagtailFilterSet):
    status = ChoiceFilter(
        choices=NewsletterSubscription.Status.choices,
        label=_("Status"),
        empty_label=_("All"),
        method="filter_status",
        widget=forms.RadioSelect,
    )
    preference = ChoiceFilter(
        choices=tuple(PREFERENCE_LABELS.items()),
        label=_("Newsletter preference"),
        empty_label=_("All"),
        method="filter_preference",
        widget=forms.RadioSelect,
    )

    class Meta:
        model = NewsletterSubscription
        fields = ("status", "preference", "language")

    def filter_status(self, queryset, name, value):
        return queryset.with_status(value)

    def filter_preference(self, queryset, name, value):
        return queryset.filter(publications_only=value == "publications")


class NewsletterSubscribersView(PermissionRequiredMixin, BaseListingView):
    permission_required = VIEW_SUBSCRIBERS_PERMISSION
    raise_exception = True
    model = NewsletterSubscription
    page_title = _("Newsletter subscribers")
    header_icon = "group"
    verbose_name_plural = _("subscribers")
    index_url_name = "newsletter_subscriptions"
    index_results_url_name = "newsletter_subscriptions_results"
    results_template_name = "home/newsletter/admin/subscriber_results.html"
    filterset_class = SubscriberFilters
    is_searchable = True
    search_fields = ("email",)
    columns = subscriber_columns(sortable=True)
    default_ordering = ("-confirmation_requested_at", "-pk")
    paginate_by = 50

    def get_base_queryset(self):
        return subscriptions_for_site(self.request)


class NewsletterSubscribersPanel(Component):
    name = "newsletter_subscribers"
    order = 225
    template_name = "home/newsletter/admin/dashboard_panel.html"

    def get_context_data(self, parent_context):
        context = super().get_context_data(parent_context)
        subscriptions = subscriptions_for_site(parent_context["request"])
        status_filter = NewsletterSubscription.status_filter
        status = NewsletterSubscription.Status
        active = status_filter(status.ACTIVE)
        context["counts"] = subscriptions.aggregate(
            active=Count("pk", filter=active),
            publications_only=Count("pk", filter=active & Q(publications_only=True)),
            pending=Count("pk", filter=status_filter(status.PENDING)),
            unsubscribed=Count("pk", filter=status_filter(status.UNSUBSCRIBED)),
        )
        recent_subscriptions = list(subscriptions.order_by("-confirmation_requested_at", "-pk")[:8])
        if recent_subscriptions:
            context["table"] = Table(
                subscriber_columns(), recent_subscriptions,
                classname="listing newsletter-subscriber-preview",
                caption=_("Recent newsletter subscriptions"),
            )
        return context
