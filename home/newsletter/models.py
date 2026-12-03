import uuid

from django.db import models
from django.utils import timezone


class NewsCategory(models.TextChoices):
    GENERAL = "general", "General news"
    PUBLICATION = "publication", "Publication announcement"


class NewsletterLanguage(models.TextChoices):
    CZECH = "cs", "Čeština"
    ENGLISH = "en", "English"


class NewsletterSubscriptionQuerySet(models.QuerySet):
    def with_status(self, status):
        return self.filter(self.model.status_filter(status))


class NewsletterSubscription(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending confirmation"
        ACTIVE = "active", "Subscribed"
        UNSUBSCRIBED = "unsubscribed", "Unsubscribed"

    site = models.ForeignKey("wagtailcore.Site", on_delete=models.CASCADE)
    email = models.EmailField()
    language = models.CharField(max_length=2, choices=NewsletterLanguage)
    publications_only = models.BooleanField(default=False)
    confirmation_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, null=True)
    confirmation_requested_at = models.DateTimeField(default=timezone.now)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    unsubscribed_at = models.DateTimeField(null=True, blank=True)
    unsubscribe_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    objects = NewsletterSubscriptionQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["site", "email"], name="newsletter_site_email_unique"),
        ]
        indexes = [models.Index(fields=["site", "language", "confirmed_at"], name="newsletter_audience_idx")]

    @classmethod
    def status_filter(cls, status):
        return {
            cls.Status.PENDING: models.Q(confirmed_at__isnull=True, unsubscribed_at__isnull=True),
            cls.Status.ACTIVE: models.Q(confirmed_at__isnull=False, unsubscribed_at__isnull=True),
            cls.Status.UNSUBSCRIBED: models.Q(unsubscribed_at__isnull=False),
        }[status]

    @property
    def status(self):
        if self.unsubscribed_at:
            return self.Status.UNSUBSCRIBED
        if self.confirmed_at:
            return self.Status.ACTIVE
        return self.Status.PENDING


class NewsletterEdition(models.Model):
    news = models.OneToOneField("home.NewsPage", on_delete=models.CASCADE, primary_key=True)


class NewsletterDelivery(models.Model):
    subscription = models.ForeignKey(NewsletterSubscription, on_delete=models.CASCADE)
    # A delivery without a news page is the address confirmation.
    news = models.ForeignKey("home.NewsPage", on_delete=models.CASCADE, null=True, blank=True)
    available_at = models.DateTimeField(default=timezone.now)
    sent_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["subscription", "news"], name="newsletter_news_delivery_unique"),
            models.UniqueConstraint(
                fields=["subscription"], condition=models.Q(news__isnull=True),
                name="newsletter_confirmation_delivery_unique",
            ),
        ]
        indexes = [models.Index(
            fields=["available_at"], condition=models.Q(sent_at__isnull=True, cancelled_at__isnull=True),
            name="newsletter_pending_idx",
        )]
