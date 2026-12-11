from django.conf import settings
from django.db import transaction
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.template.response import TemplateResponse
from django.utils import timezone, translation
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from wagtail.models import Site

from .copy import newsletter_copy
from .delivery import CONFIRMATION_LIFETIME, request_subscription
from .forms import NewsletterSignupForm
from .models import NewsletterLanguage, NewsletterSubscription


def signup_available(language):
    return settings.NEWSLETTER_EMAIL_ENABLED and language in NewsletterLanguage.values


def signup_context(page, request, form=None):
    language = page.locale.language_code
    return {
        "newsletter_copy": newsletter_copy(language),
        "newsletter_form": form if form is not None else NewsletterSignupForm(language=language),
        "newsletter_available": signup_available(language),
        "newsletter_requested": request.GET.get("newsletter") == "check-email",
    }


def subscribe(page, request):
    language = page.locale.language_code
    form = NewsletterSignupForm(request.POST, language=language)
    site = Site.find_for_request(request)
    if signup_available(language) and site is not None and form.is_valid():
        request_subscription(site, language=language, **form.cleaned_data)
        return HttpResponseRedirect(f"{page.get_url(request=request)}?newsletter=check-email#newsletter-result")
    return TemplateResponse(request, page.get_template(request), page.get_context(request, newsletter_form=form))


@never_cache
@require_http_methods(["GET", "POST"])
def newsletter_action(request, action, token):
    if action not in {"confirm", "unsubscribe"}:
        raise Http404

    token_field = "confirmation_token" if action == "confirm" else "unsubscribe_token"
    subscriptions = NewsletterSubscription.objects.filter(site=Site.find_for_request(request), **{token_field: token})
    if action == "confirm":
        subscriptions = subscriptions.exclude(
            NewsletterSubscription.status_filter(NewsletterSubscription.Status.ACTIVE),
        ).filter(confirmation_requested_at__gt=timezone.now() - CONFIRMATION_LIFETIME)
    else:
        subscriptions = subscriptions.with_status(NewsletterSubscription.Status.ACTIVE)

    with transaction.atomic():
        subscription = subscriptions.select_for_update().first() if request.method == "POST" else subscriptions.first()
        completed = False
        if subscription and request.method == "POST":
            now = timezone.now()
            if action == "confirm":
                subscriptions.update(confirmed_at=now, confirmation_token=None, unsubscribed_at=None)
            else:
                subscriptions.update(unsubscribed_at=now, confirmation_token=None)
                subscription.newsletterdelivery_set.filter(
                    sent_at__isnull=True, cancelled_at__isnull=True,
                ).update(cancelled_at=now)
            completed = True

    language = subscription.language if subscription else translation.get_language()
    copy = newsletter_copy(language)
    if completed:
        heading = copy["confirmed" if action == "confirm" else "unsubscribed"]
    else:
        heading = copy[f"{action}_title" if subscription else "invalid_title"]
    with translation.override(language):
        index = newsletter_index(request, language)
        response = render(request, "home/newsletter/action.html", {
            "heading": heading,
            "description": copy[f"{action}_description" if subscription else "invalid_link"],
            "button": copy[f"{action}_action"] if subscription else "",
            "completed": completed,
            "news_url": f"{index.get_url(request=request)}#newsletter" if index else "",
            "news_label": copy["news"],
        }, status=200 if subscription else 404)
    response["Referrer-Policy"] = "no-referrer"
    response["X-Robots-Tag"] = "noindex"
    return response


def newsletter_index(request, language):
    from home.models import NewsIndexPage

    site = Site.find_for_request(request)
    if site is None:
        return None
    root = site.root_page
    if root.locale.language_code != language:
        root = root.get_translations().live().filter(locale__language_code=language).first()
    return NewsIndexPage.objects.child_of(root).live().first() if root else None
