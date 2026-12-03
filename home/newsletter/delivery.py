import logging
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import timedelta
from html import unescape
from smtplib import SMTPException
from time import sleep

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import OperationalError, close_old_connections, transaction
from django.db.models import F
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.html import strip_tags

from .copy import newsletter_copy
from .models import NewsCategory, NewsletterDelivery, NewsletterEdition, NewsletterLanguage, NewsletterSubscription


logger = logging.getLogger(__name__)
CONFIRMATION_LIFETIME = timedelta(days=2)
CONFIRMATION_COOLDOWN = timedelta(minutes=10)
DELIVERY_LEASE = timedelta(minutes=5)
_delivery_suppressed = ContextVar("newsletter_delivery_suppressed", default=False)


@contextmanager
def suppress_newsletter():
    """Editorial snapshot imports and training content must not email subscribers."""
    previous = _delivery_suppressed.set(True)
    try:
        yield
    finally:
        _delivery_suppressed.reset(previous)


@transaction.atomic
def request_subscription(site, *, email, language, category):
    subscription, created = NewsletterSubscription.objects.select_for_update().get_or_create(
        site=site, email=email, defaults={
            "language": language,
            "publications_only": category == "publications",
        },
    )
    now = timezone.now()
    if not created:
        if subscription.status == NewsletterSubscription.Status.ACTIVE or (
            subscription.confirmation_token and now - subscription.confirmation_requested_at < CONFIRMATION_COOLDOWN
        ):
            return
        subscription.language = language
        subscription.publications_only = category == "publications"
        subscription.confirmation_token = uuid.uuid4()
        subscription.confirmation_requested_at = now
        if subscription.unsubscribed_at:
            subscription.unsubscribe_token = uuid.uuid4()
        subscription.save(update_fields=[
            "language", "publications_only", "confirmation_token", "confirmation_requested_at",
            "unsubscribe_token",
        ])
    NewsletterDelivery.objects.update_or_create(
        subscription=subscription, news=None,
        defaults={"available_at": now, "sent_at": None, "cancelled_at": None, "attempts": 0},
    )


def public_news_url(news):
    if not news.live or news.get_ancestors().filter(live=False).exists() or news.get_view_restrictions():
        return None
    return news.get_url_parts()


@transaction.atomic
def queue_published_news(sender, instance, revision, **kwargs):
    if (
        instance.alias_of_id
        or revision is None
        or instance.live_revision_id != revision.pk
        or not instance.last_published_at
        or instance.locale.language_code not in NewsletterLanguage.values
    ):
        return

    if _delivery_suppressed.get():
        NewsletterEdition.objects.get_or_create(news=instance)
        return
    url_parts = public_news_url(instance)
    if not url_parts or not url_parts[1] or not url_parts[2]:
        return
    _, first_edition = NewsletterEdition.objects.get_or_create(news=instance)
    if not first_edition:
        return
    subscribers = NewsletterSubscription.objects.with_status(NewsletterSubscription.Status.ACTIVE).filter(
        site_id=url_parts[0],
        language=instance.locale.language_code,
        confirmed_at__lte=instance.last_published_at,
    )
    if instance.newsletter_category != NewsCategory.PUBLICATION:
        subscribers = subscribers.filter(publications_only=False)
    # Opt-out locks the same subscription before cancelling queued mail.
    recipient_ids = subscribers.select_for_update().order_by("pk").values_list("pk", flat=True)
    NewsletterDelivery.objects.bulk_create([
        NewsletterDelivery(subscription_id=pk, news_id=instance.pk)
        for pk in recipient_ids
    ], ignore_conflicts=True, batch_size=500)


def action_url(subscription, action, token):
    with translation.override(subscription.language):
        path = reverse("newsletter_action", kwargs={"action": action, "token": token})
    return subscription.site.root_url.rstrip("/") + path


def build_message(delivery):
    subscription = delivery.subscription
    active = subscription.status == NewsletterSubscription.Status.ACTIVE
    copy = newsletter_copy(subscription.language)
    news = delivery.news
    if news is None:
        if (
            active
            or not subscription.confirmation_token
            or timezone.now() - subscription.confirmation_requested_at >= CONFIRMATION_LIFETIME
        ):
            return None
        link = action_url(subscription, "confirm", subscription.confirmation_token)
        return EmailMessage(
            copy["confirm_subject"],
            f'{copy["confirm_email"]}\n\n{link}\n\n{copy["confirm_ignore"]}',
            to=[subscription.email],
        )

    url_parts = public_news_url(news)
    if (
        not active
        or not url_parts or url_parts[0] != subscription.site_id
        or not url_parts[1] or not url_parts[2]
        or news.locale.language_code != subscription.language
    ):
        return None
    article_url = url_parts[1] + url_parts[2]
    unsubscribe_url = action_url(subscription, "unsubscribe", subscription.unsubscribe_token)
    intro = unescape(strip_tags(news.intro)).strip()
    body = "\n\n".join(filter(None, [
        news.title, intro, article_url, f'{copy["unsubscribe_action"]}: {unsubscribe_url}',
    ]))
    title = " ".join(news.title.splitlines())
    return EmailMessage(
        f"BIG Lab · {title}", body, to=[subscription.email],
        headers={"List-Unsubscribe": f"<{unsubscribe_url}>"},
    )


def send_due_newsletter(*, batch_size=100):
    if not settings.NEWSLETTER_EMAIL_ENABLED:
        return 0
    pending = NewsletterDelivery.objects.filter(sent_at__isnull=True, cancelled_at__isnull=True)
    due = pending.filter(available_at__lte=timezone.now()).order_by("available_at", "pk")
    sent = 0
    for pk in list(due.values_list("pk", flat=True)[:batch_size]):
        now = timezone.now()
        lease_end = now + DELIVERY_LEASE
        # Claim before SMTP, without holding a database write lock during network I/O.
        if not pending.filter(pk=pk, available_at__lte=now).update(available_at=lease_end, attempts=F("attempts") + 1):
            continue
        claim = pending.filter(pk=pk, available_at=lease_end)
        delivery = claim.select_related("subscription__site", "news__locale").first()
        if delivery is None:
            continue
        message = build_message(delivery)
        if message is None:
            claim.update(cancelled_at=timezone.now())
            continue
        if not claim.exists():
            continue
        try:
            if not message.send():
                raise SMTPException("The mail backend did not accept the message")
        except OSError as error:
            delay = timedelta(minutes=min(2 ** min(delivery.attempts, 8), 240))
            claim.update(available_at=timezone.now() + delay)
            logger.warning("Newsletter delivery %s failed (%s). Retrying in %s.", pk, type(error).__name__, delay)
        else:
            claim.update(sent_at=timezone.now())
            sent += 1
    return sent


def watch_newsletter():
    # Gunicorn starts this after forking a worker. The management command shares this loop.
    while True:
        close_old_connections()
        try:
            send_due_newsletter()
        except OperationalError:
            logger.exception("Newsletter queue is temporarily unavailable.")
        finally:
            close_old_connections()
        sleep(5)
