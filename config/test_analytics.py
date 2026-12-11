from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase, override_settings
from wagtail.models import Locale, Page, PageViewRestriction, Site

from home.models import ContentPage, HomePage
from home.newsletter.models import NewsletterSubscription


class AnalyticsConsentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        root = Page.get_first_root_node()
        cls.homepage = root.add_child(instance=HomePage(title="BIG Lab", slug="lab"))
        czech, _ = Locale.objects.get_or_create(language_code="cs")
        cls.homepage.copy_for_translation(czech).save_revision().publish()
        Site.objects.all().delete()
        cls.site = Site.objects.create(hostname="testserver", is_default_site=True, root_page=cls.homepage)
        private = cls.homepage.add_child(instance=ContentPage(title="Private", slug="private"))
        private.add_child(instance=ContentPage(title="Members", slug="members"))
        PageViewRestriction.objects.create(page=private, restriction_type=PageViewRestriction.LOGIN)

    def test_unconfigured_site_renders_no_analytics_assets_or_controls(self):
        response = self.client.get("/en/")
        self.assertNotContains(response, "analytics-consent")
        self.assertNotContains(response, "googletagmanager.com")

    @override_settings(GOOGLE_ANALYTICS_MEASUREMENT_ID="G-TEST123456")
    def test_default_notice_matches_the_page_language(self):
        for home, notice, title in (
            ("/en/", "/privacy/", "Analytics privacy notice"),
            ("/cs/", "/cs/privacy/", "Ochrana soukromí při měření návštěvnosti"),
        ):
            with self.subTest(home=home):
                document = BeautifulSoup(self.client.get(home).content, "html.parser")
                self.assertEqual(document.select_one("#analytics-consent a")["href"], notice)
                response = self.client.get(notice)
                self.assertContains(response, title)
                self.assertNotContains(response, "analytics-consent")

    @override_settings(
        GOOGLE_ANALYTICS_MEASUREMENT_ID="G-TEST123456",
        GOOGLE_ANALYTICS_PRIVACY_URL="https://example.org/privacy/",
    )
    def test_public_page_offers_localized_choices_without_embedding_a_google_script(self):
        for path, labels in (
            ("/en/", ("Allow analytics", "Decline analytics")),
            ("/cs/", ("Povolit analytiku", "Odmítnout analytiku")),
        ):
            with self.subTest(path=path):
                response = self.client.get(path + "?private-example=123")
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "googletagmanager.com")

                document = BeautifulSoup(response.content, "html.parser")
                panel = document.select_one("#analytics-consent")
                self.assertTrue(panel.has_attr("hidden"))
                self.assertEqual(panel["data-analytics-id"], "G-TEST123456")
                self.assertEqual(panel["data-page-url"], "http://testserver" + path)
                self.assertEqual(tuple(button.get_text() for button in panel.select("[data-analytics-choice]")), labels)
                self.assertEqual(panel.select_one("a")["href"], "https://example.org/privacy/")
                self.assertIsNotNone(document.select_one('footer button[aria-controls="analytics-consent"]'))
                self.assertIsNotNone(document.select_one('script[src$="/js/analytics-consent.js"][defer]'))

    @override_settings(
        GOOGLE_ANALYTICS_MEASUREMENT_ID="G-TEST123456",
        GOOGLE_ANALYTICS_PRIVACY_URL="https://example.org/privacy/",
    )
    def test_preview_private_newsletter_and_error_pages_have_no_analytics(self):
        request = RequestFactory().get("/en/")
        request.user = AnonymousUser()
        request.is_preview = True
        self.assertNotContains(self.homepage.serve_preview(request, "").render(), "analytics-consent")

        user = get_user_model().objects.create_user(username="member")
        self.client.force_login(user)
        subscription = NewsletterSubscription.objects.create(site=self.site, email="reader@example.org")
        for path, status in (
            ("/private/members/", 200),
            (f"/newsletter/confirm/{subscription.confirmation_token}/", 200),
            ("/missing-page/", 404),
        ):
            with self.subTest(path=path):
                self.assertNotContains(self.client.get(path), "analytics-consent", status_code=status)
