from datetime import date
from smtplib import SMTPServerDisconnected
from unittest.mock import patch
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from wagtail.actions.convert_alias import ConvertAliasPageAction
from wagtail.models import Locale, Page, PageViewRestriction, Site

from home.models import HomePage, NewsIndexPage, NewsPage
from home.newsletter.delivery import action_url, send_due_newsletter, suppress_newsletter
from home.newsletter.models import NewsCategory, NewsletterDelivery, NewsletterSubscription


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class NewsletterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.site = Site.objects.get(is_default_site=True)
        cls.site.hostname = "testserver"
        cls.site.save(update_fields=["hostname"])
        root = cls.site.root_page
        cls.czech_locale = Locale.objects.get(language_code="cs")
        czech_root = Page.get_first_root_node().add_child(instance=HomePage(
            title="Zkušební domovská stránka", translation_key=root.translation_key, locale=cls.czech_locale,
        ))
        cls.english = root.add_child(instance=NewsIndexPage(title="Newsletter test news"))
        cls.czech = czech_root.add_child(instance=NewsIndexPage(
            title="Zkušební novinky", translation_key=cls.english.translation_key, locale=cls.czech_locale,
        ))

    def subscribe(self, email, language="en", publications_only=False):
        return NewsletterSubscription.objects.create(
            site=self.site, email=email, language=language, publications_only=publications_only,
            confirmed_at=timezone.now(),
        )

    def article(self, index, title, *, category=NewsCategory.GENERAL):
        return index.add_child(instance=NewsPage(
            title=title, date=date(2026, 12, 1), intro="<p>Article introduction</p>",
            locale=index.locale, newsletter_category=category, live=False,
        ))

    def test_signup_confirms_address_before_receiving_and_unsubscribes(self):
        index_url = self.czech.url
        signup = self.client.get(index_url)
        self.assertContains(signup, "Odběr novinek")
        form = BeautifulSoup(signup.content, "html.parser").select_one("#newsletter form")
        self.assertEqual(form.select_one("fieldset legend").get_text(strip=True), "Typ novinek")
        self.assertEqual(form.select_one('input[type="radio"][checked]')['value'], "all")
        self.assertIsNone(form.select_one('[name="language"]'))
        self.assertEqual(form.button["aria-describedby"], "newsletter-signup-help")
        self.assertEqual(form.select_one("#newsletter-signup-help").get_text(strip=True), "Odběr můžete kdykoli zrušit.")
        response = self.client.post(index_url, {"email": "invalid", "category": "publications"})
        self.assertContains(response, "Zadejte platnou e-mailovou adresu.")
        invalid_category = self.client.post(index_url, {"email": "reader@example.org", "category": "invalid"})
        invalid_form = BeautifulSoup(invalid_category.content, "html.parser").select_one("#newsletter form")
        group = invalid_form.select_one("fieldset")
        self.assertEqual(group["aria-describedby"], group.select_one(".errorlist")["id"])
        values = {"email": "Reader@Example.org", "language": "en", "category": "publications"}
        response = self.client.post(index_url, values)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.endswith("#newsletter-result"))
        result = self.client.get(response.url)
        self.assertContains(result, "pošleme vám potvrzovací odkaz")
        self.assertContains(result, "Zkontrolujte svou e-mailovou schránku")
        self.assertContains(result, 'id="newsletter-result" role="status" tabindex="-1"')
        self.client.post(index_url, {**values, "email": "reader@example.org"})
        subscription = NewsletterSubscription.objects.get()
        self.assertEqual(subscription.email, "reader@example.org")
        self.assertEqual(subscription.language, "cs")
        self.assertTrue(subscription.publications_only)
        self.assertIsNone(subscription.confirmed_at)

        self.article(self.czech, "Než čtenář potvrdil odběr", category=NewsCategory.PUBLICATION).save_revision().publish()
        self.assertEqual(send_due_newsletter(), 1)
        self.assertEqual(mail.outbox[0].to, ["reader@example.org"])
        self.assertIn("Potvrďte odběr novinek", mail.outbox[0].subject)
        confirm_url = urlsplit(action_url(subscription, "confirm", subscription.confirmation_token)).path
        self.assertIn(confirm_url, mail.outbox[0].body)
        self.assertContains(self.client.get(confirm_url), "Potvrdit odběr")
        subscription.refresh_from_db()
        self.assertIsNone(subscription.confirmed_at)
        subscribed = self.client.post(confirm_url)
        self.assertContains(subscribed, '<h1 id="newsletter-title">Přihlásili jste se k odběru novinek z BIG Labu.</h1>')
        self.assertContains(subscribed, "<title>Přihlásili jste se k odběru novinek z BIG Labu.</title>")
        self.assertContains(subscribed, f'<a class="newsletter-return" href="{index_url}#newsletter">Novinky</a>')
        subscription.refresh_from_db()
        self.assertIsNotNone(subscription.confirmed_at)

        self.article(self.czech, "Další výzkumný článek", category=NewsCategory.PUBLICATION).save_revision().publish()
        self.assertEqual(send_due_newsletter(), 1)
        unsubscribe_url = urlsplit(action_url(subscription, "unsubscribe", subscription.unsubscribe_token)).path
        self.assertIn(unsubscribe_url, mail.outbox[-1].extra_headers["List-Unsubscribe"])
        self.assertContains(self.client.get(unsubscribe_url), "Odhlásit odběr")
        self.assertTrue(NewsletterSubscription.objects.filter(pk=subscription.pk).exists())
        unsubscribed = self.client.post(unsubscribe_url)
        self.assertContains(unsubscribed, '<h1 id="newsletter-title">Odhlásili jste se z odběru novinek z BIG Labu.</h1>')
        self.assertContains(unsubscribed, "<title>Odhlásili jste se z odběru novinek z BIG Labu.</title>")
        subscription.refresh_from_db()
        self.assertIsNotNone(subscription.confirmed_at)
        self.assertIsNotNone(subscription.unsubscribed_at)
        self.assertTrue(subscription.publications_only)

    def test_english_signup_uses_the_page_language(self):
        index_url = self.english.url
        signup = self.client.get(index_url)
        form = BeautifulSoup(signup.content, "html.parser").select_one("#newsletter form")
        self.assertIsNone(form.select_one('[name="language"]'))
        self.assertEqual(form.select_one("#newsletter-signup-help").get_text(strip=True), "You can unsubscribe at any time.")

        response = self.client.post(index_url, {"email": "reader@example.org", "category": "all"})
        self.assertEqual(response.status_code, 302)
        subscription = NewsletterSubscription.objects.get()
        self.assertEqual(subscription.language, "en")
        self.assertFalse(subscription.publications_only)
        self.assertEqual(send_due_newsletter(), 1)
        self.assertEqual(mail.outbox[0].subject, "Confirm your BIG Lab newsletter subscription")

    def test_unsubscribe_cancels_the_queue_and_resubscribe_requires_confirmation(self):
        subscriber = self.subscribe("reader@example.org", publications_only=True)
        old_news = self.article(self.english, "Queued before unsubscribe", category=NewsCategory.PUBLICATION)
        old_news.save_revision().publish()
        delivery = NewsletterDelivery.objects.get(news=old_news, subscription=subscriber)
        old_unsubscribe_url = urlsplit(action_url(subscriber, "unsubscribe", subscriber.unsubscribe_token)).path

        self.assertEqual(self.client.post(old_unsubscribe_url).status_code, 200)
        delivery.refresh_from_db()
        self.assertIsNotNone(delivery.cancelled_at)
        self.article(self.english, "Published after unsubscribe", category=NewsCategory.PUBLICATION).save_revision().publish()
        self.assertEqual(NewsletterDelivery.objects.filter(subscription=subscriber, news__isnull=False).count(), 1)
        self.assertEqual(send_due_newsletter(), 0)

        self.assertEqual(self.client.post(self.czech.url, {"email": subscriber.email, "category": "all"}).status_code, 302)
        subscriber.refresh_from_db()
        self.assertIsNotNone(subscriber.unsubscribed_at)
        self.assertEqual(send_due_newsletter(), 1)
        self.assertIn("Potvrďte odběr novinek", mail.outbox[0].subject)
        confirm_url = urlsplit(action_url(subscriber, "confirm", subscriber.confirmation_token)).path
        self.assertEqual(self.client.post(confirm_url).status_code, 200)
        subscriber.refresh_from_db()
        self.assertIsNone(subscriber.unsubscribed_at)
        self.assertEqual(subscriber.language, "cs")
        self.assertFalse(subscriber.publications_only)
        self.assertEqual(self.client.post(old_unsubscribe_url).status_code, 404)

        self.article(self.czech, "Zpráva po potvrzení odběru").save_revision().publish()
        self.assertEqual(send_due_newsletter(), 1)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("Zpráva po potvrzení odběru", mail.outbox[-1].subject)

    def test_publish_respects_preferences_language_and_deduplication(self):
        all_news = self.subscribe("all@example.org")
        publications = self.subscribe("research@example.org", publications_only=True)
        czech = self.subscribe("czech@example.org", language="cs")
        general = self.article(self.english, "From the lab")
        draft = general.save_revision()
        self.assertFalse(NewsletterDelivery.objects.exists())
        draft.publish()
        self.assertEqual(send_due_newsletter(), 1)
        self.assertEqual(mail.outbox[0].to, [all_news.email])

        general.refresh_from_db()
        general.title = "An edited news article"
        general.newsletter_category = NewsCategory.PUBLICATION
        general.save_revision().publish()
        self.assertEqual(send_due_newsletter(), 0)

        publication = self.article(self.english, "A new publication", category=NewsCategory.PUBLICATION)
        publication.save_revision().publish()
        self.assertEqual(send_due_newsletter(), 2)
        self.assertCountEqual([item.to[0] for item in mail.outbox[1:]], [all_news.email, publications.email])
        self.assertTrue(all(publication.url in item.body for item in mail.outbox[1:]))

        publication.refresh_from_db()
        alias = publication.copy_for_translation(self.czech_locale, alias=True).specific
        self.assertEqual(send_due_newsletter(), 0)
        ConvertAliasPageAction(alias).execute()
        alias.title = "Nová publikace"
        alias.save_revision().publish()
        self.assertEqual(send_due_newsletter(), 1)
        self.assertEqual(mail.outbox[-1].to, [czech.email])
        self.assertIn("Nová publikace", mail.outbox[-1].subject)

    def test_failed_delivery_retries_without_resending_successes(self):
        subscriber = self.subscribe("reader@example.org")
        news = self.article(self.english, "A news article")
        news.save_revision().publish()
        with patch("home.newsletter.delivery.EmailMessage.send", side_effect=SMTPServerDisconnected), self.assertLogs(
            "home.newsletter.delivery", level="WARNING",
        ):
            self.assertEqual(send_due_newsletter(), 0)
        delivery = NewsletterDelivery.objects.get(news=news, subscription=subscriber)
        self.assertGreater(delivery.available_at, timezone.now())
        self.assertIsNone(delivery.sent_at)
        self.assertEqual(send_due_newsletter(), 0)
        NewsletterDelivery.objects.filter(pk=delivery.pk).update(available_at=timezone.now())
        self.assertEqual(send_due_newsletter(), 1)
        self.assertEqual(send_due_newsletter(), 0)

    def test_private_and_imported_articles_do_not_send(self):
        self.subscribe("reader@example.org")
        private = self.article(self.english, "Private article")
        PageViewRestriction.objects.create(page=private, restriction_type=PageViewRestriction.LOGIN)
        private.save_revision().publish()
        imported = self.article(self.english, "Imported article")
        with suppress_newsletter():
            imported.save_revision().publish()
        imported.refresh_from_db()
        imported.save_revision().publish()
        self.assertFalse(NewsletterDelivery.objects.exists())


class NewsletterAdminTests(TestCase):
    list_url = "/admin/newsletter/subscriptions/"

    @classmethod
    def setUpTestData(cls):
        site = Site.objects.get(is_default_site=True)
        another_site = Site.objects.create(hostname="another-newsletter.example.org", root_page=site.root_page)
        now = timezone.now()
        cls.all_news = NewsletterSubscription.objects.create(
            site=site, email="all-news@example.org", language="en", confirmed_at=now,
        )
        cls.publications = NewsletterSubscription.objects.create(
            site=site, email="publications@example.org", language="cs", publications_only=True, confirmed_at=now,
        )
        cls.pending = NewsletterSubscription.objects.create(site=site, email="pending@example.org", language="en")
        cls.unsubscribed = NewsletterSubscription.objects.create(
            site=site, email="unsubscribed@example.org", language="cs", publications_only=True,
            confirmed_at=now, unsubscribed_at=now,
        )
        cls.other_site = NewsletterSubscription.objects.create(
            site=another_site, email="other-site@example.org", language="en", confirmed_at=now,
        )
        cls.editor = get_user_model().objects.create_user(username="newsletter-admin-test")
        cls.editor.groups.add(Group.objects.get(name="Editors"))

    def setUp(self):
        Site.clear_site_root_paths_cache()
        self.addCleanup(Site.clear_site_root_paths_cache)

    def test_subscriber_records_require_permission(self):
        public = self.client.get("/news/")
        self.assertNotContains(public, self.all_news.email)
        self.client.force_login(self.editor)
        dashboard = self.client.get("/admin/")
        self.assertNotContains(dashboard, self.all_news.email)
        self.assertNotContains(dashboard, self.list_url)
        ajax = {"X-Requested-With": "XMLHttpRequest"}
        self.assertEqual(self.client.get(self.list_url, headers=ajax).status_code, 403)
        self.assertEqual(self.client.get(f"{self.list_url}results/", headers=ajax).status_code, 403)

    def test_homepage_and_filtered_subscriber_list(self):
        self.editor.user_permissions.add(Permission.objects.get(
            content_type__app_label="home", codename="view_newslettersubscription",
        ))
        self.client.force_login(self.editor)
        dashboard = self.client.get("/admin/")
        for subscriber in (self.all_news, self.publications, self.pending, self.unsubscribed):
            self.assertContains(dashboard, subscriber.email)
        self.assertNotContains(dashboard, self.other_site.email)
        self.assertContains(dashboard, self.list_url)
        panel = BeautifulSoup(dashboard.content, "html.parser")
        for label, count in {"active": "2", "publications-only": "1", "pending": "1", "unsubscribed": "1"}.items():
            self.assertEqual(panel.select_one(f"#newsletter-{label}-count").get_text(strip=True), count)

        unsubscribed = self.client.get(self.list_url, {"status": "unsubscribed"})
        self.assertContains(unsubscribed, self.unsubscribed.email)
        self.assertNotContains(unsubscribed, self.publications.email)
        publics = self.client.get(self.list_url, {"preference": "publications", "status": "active"})
        self.assertContains(publics, self.publications.email)
        self.assertNotContains(publics, self.all_news.email)
        self.assertNotContains(publics, self.unsubscribed.email)
        search = self.client.get(self.list_url, {"q": "pending@"})
        self.assertContains(search, self.pending.email)
        self.assertNotContains(search, self.all_news.email)
