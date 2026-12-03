from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .newsletter.admin_views import subscription_preference, subscription_status_label
from .newsletter.models import NewsletterSubscription


class SubscriberStatusFilter(admin.SimpleListFilter):
    title = _("Status")
    parameter_name = "status"

    def lookups(self, request, model_admin):
        return NewsletterSubscription.Status.choices

    def queryset(self, request, queryset):
        value = self.value()
        return queryset.with_status(value) if value in NewsletterSubscription.Status.values else queryset


@admin.register(NewsletterSubscription)
class NewsletterSubscriptionAdmin(admin.ModelAdmin):
    list_display = ("email", "newsletter_status", "newsletter_preference", "language", "confirmed_at", "unsubscribed_at", "site")
    list_filter = (SubscriberStatusFilter, "language", "publications_only", "site")
    fields = (*list_display, "confirmation_requested_at")
    readonly_fields = fields
    search_fields = ("email",)

    @admin.display(description=_("Status"))
    def newsletter_status(self, subscription):
        return subscription_status_label(subscription)

    @admin.display(description=_("Newsletter preference"))
    def newsletter_preference(self, subscription):
        return subscription_preference(subscription)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
