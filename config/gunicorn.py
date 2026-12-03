from threading import Thread


def post_worker_init(worker):
    from django.conf import settings
    from home.newsletter.delivery import watch_newsletter

    if settings.NEWSLETTER_EMAIL_ENABLED:
        Thread(target=watch_newsletter, name="newsletter-delivery", daemon=True).start()
