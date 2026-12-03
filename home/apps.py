from django.apps import AppConfig


class HomeConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "home"

    def ready(self):
        from .animated_images import register
        from .models import NewsPage
        from .newsletter.delivery import queue_published_news
        from wagtail.signals import page_published

        register()
        page_published.connect(queue_published_news, sender=NewsPage, dispatch_uid="home.newsletter")
