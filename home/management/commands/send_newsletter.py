from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from home.newsletter.delivery import send_due_newsletter, watch_newsletter


class Command(BaseCommand):
    help = "Send pending newsletter emails with the configured Django email backend."

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true", help="Keep processing new and retried emails.")

    def handle(self, *args, **options):
        if not settings.NEWSLETTER_EMAIL_ENABLED:
            raise CommandError("Configure SMTP before sending newsletter emails.")
        if options["watch"]:
            watch_newsletter()
        else:
            delivered = send_due_newsletter()
            self.stdout.write(f"Newsletter emails sent: {delivered}")
