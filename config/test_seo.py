from datetime import timedelta
from urllib.parse import urlsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup
from django.test import TestCase, override_settings
from django.utils import timezone
from wagtail.models import Locale, Page, PageViewRestriction, Site

from home.models import ContentPage, HomePage, ProjectPage, ProjectsIndexPage, SciencePage
from home.newsletter.models import NewsletterSubscription


class SearchIndexingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        tree_root = Page.get_first_root_node()
        cls.home = tree_root.add_child(instance=HomePage(
            title="BIG Lab", slug="lab", hero_summary="Research across social settings.",
        ))
        czech, _ = Locale.objects.get_or_create(language_code="cs")
        cls.czech_home = cls.home.copy_for_translation(czech)
        cls.czech_home.hero_summary = "Výzkum v různých sociálních prostředích."
        cls.czech_home.save_revision().publish()
        Site.objects.all().delete()
        cls.site = Site.objects.create(hostname="localhost", root_page=cls.home, is_default_site=True)

        cls.science = cls.home.add_child(instance=SciencePage(
            title="Research", slug="science", intro="<p>Research &amp; analysis.</p>",
            sections=[
                ("publications", {"is_visible": True, "intro": "<p>Publication <strong>catalogue</strong>.</p>"}),
                ("project_list", {"is_visible": True, "status": "finished"}),
            ],
        ))
        cls.czech_science = cls.science.copy_for_translation(czech)
        cls.czech_science.slug = "vyzkum"
        cls.czech_science.sections = [("publications", {"is_visible": True})]
        cls.czech_science.save_revision().publish()
        cls.topic = cls.science.add_child(instance=ContentPage(title="A research topic", slug="topic"))

        projects = cls.home.add_child(instance=ProjectsIndexPage(title="Projects", slug="projects"))
        projects.add_child(instance=ProjectPage(
            title="A finished project", slug="a-finished-project", end_date=timezone.localdate() - timedelta(days=1),
        ))

        cls.public_page = cls.home.add_child(instance=ContentPage(
            title="Public content", slug="public", intro="<p>Page introduction.</p>",
            search_description="Editor’s search description.",
        ))
        cls.public_page.create_alias(parent=cls.home, update_slug="public-copy")
        cls.private_translation = cls.public_page.copy_for_translation(czech)
        cls.private_translation.save_revision().publish()
        PageViewRestriction.objects.create(page=cls.private_translation, restriction_type=PageViewRestriction.LOGIN)
        cls.private_translation.add_child(instance=ContentPage(title="Inherited restriction", slug="restricted-child"))
        cls.home.add_child(instance=ContentPage(title="Draft content", slug="draft", live=False))

    def test_robots_advertises_public_sitemap_and_leaves_page_assets_crawlable(self):
        response = self.client.get("/robots.txt")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/plain"))
        directives = response.content.decode().splitlines()
        self.assertIn("User-agent: *", directives)
        self.assertIn("Sitemap: http://testserver/sitemap.xml", directives)
        self.assertIn("Disallow: /admin/", directives)
        self.assertIn("Disallow: /django-admin/", directives)
        self.assertIn("Disallow: /videos/editor-preview/", directives)
        self.assertNotIn("Disallow: /", directives)
        self.assertNotIn("Disallow: /static/", directives)
        self.assertNotIn("Disallow: /media/", directives)

    def test_sitemap_contains_only_public_canonical_destinations_in_both_languages(self):
        response = self.client.get("/sitemap.xml")
        self.assertEqual(response.status_code, 200)
        self.assertIn("xml", response["Content-Type"])
        sitemap = ElementTree.fromstring(response.content)
        locations = [loc.text for loc in sitemap.findall("{*}url/{*}loc")]
        paths = {urlsplit(location).path for location in locations}
        self.assertSetEqual(paths, {
            "/en/", "/cs/", "/science/", "/science/publications/", "/science/finished-projects/",
            "/cs/vyzkum/", "/cs/vyzkum/publications/", "/projects/",
            "/projects/a-finished-project/", "/public/",
        })
        self.assertEqual(len(locations), len(paths))
        self.assertRedirects(self.client.get("/"), "/cs/")
        self.assertRedirects(self.client.get("/science/topic/"), self.science.topic_url(self.topic))
        self.assertEqual(self.client.get("/draft/").status_code, 404)
        self.assertEqual(self.client.get("/cs/vyzkum/finished-projects/").status_code, 404)

        for location in locations:
            with self.subTest(location=location):
                path = urlsplit(location).path
                self.assertEqual(self.canonical(self.html(path)), location)

    def test_hreflang_only_lists_equivalent_public_urls(self):
        homepage = self.html("/en/?utm_source=test")
        self.assertEqual(self.canonical(homepage), "http://testserver/en/")
        self.assertEqual(self.alternates(homepage)["en"], "http://testserver/en/")
        self.assertEqual(self.alternates(homepage)["cs"], "http://testserver/cs/")
        self.assertEqual(self.alternates(self.html("/cs/"))["en"], "http://testserver/en/")

        english_collection = "http://testserver/science/publications/"
        czech_collection = "http://testserver/cs/vyzkum/publications/"
        self.assertEqual(self.alternates(self.html(urlsplit(english_collection).path))["cs"], czech_collection)
        self.assertEqual(self.alternates(self.html(urlsplit(czech_collection).path))["en"], english_collection)
        self.assertNotIn("cs", self.alternates(self.html("/science/finished-projects/")))
        self.assertNotIn("cs", self.alternates(self.html("/public/")))

    def test_descriptions_reuse_the_localized_editorial_content(self):
        descriptions = {
            "/en/": "Research across social settings.",
            "/cs/": "Výzkum v různých sociálních prostředích.",
            "/science/": "Research & analysis.",
            "/science/publications/": "Publication catalogue.",
            "/public/": "Editor’s search description.",
        }
        for path, description in descriptions.items():
            with self.subTest(path=path):
                document = self.html(path)
                self.assertEqual(document.select_one('meta[name="description"]')["content"], description)
                self.assertEqual(document.select_one('meta[property="og:description"]')["content"], description)

    @override_settings(SEO_USE_WAGTAIL_SITE_ORIGIN=True, ALLOWED_HOSTS=["lab.example.org", "testserver"])
    def test_production_uses_the_wagtail_site_origin(self):
        self.site.hostname = "lab.example.org"
        self.site.port = 443
        self.site.save()
        origin = "https://lab.example.org"

        self.assertContains(self.client.get("/robots.txt"), f"Sitemap: {origin}/sitemap.xml")
        sitemap = self.client.get("/sitemap.xml")
        self.assertContains(sitemap, f"<loc>{origin}/en/</loc>")
        self.assertNotContains(sitemap, "testserver")
        self.assertRedirects(
            self.client.get("/en/?utm_source=test"), f"{origin}/en/?utm_source=test",
            status_code=301, fetch_redirect_response=False,
        )
        self.assertRedirects(self.client.get("/"), f"{origin}/", status_code=301, fetch_redirect_response=False)
        english = self.html("/en/", secure=True, HTTP_HOST="lab.example.org")
        self.assertEqual(self.canonical(english), f"{origin}/en/")
        self.assertEqual(self.alternates(english)["cs"], f"{origin}/cs/")

    def test_wagtail_aliases_are_noindex_and_are_not_language_alternates(self):
        source = self.home.add_child(instance=ContentPage(title="Source", slug="source"))
        source.copy_for_translation(self.czech_home.locale, alias=True)
        self.assertNotIn("cs", self.alternates(self.html("/source/")))

        response = self.client.get("/public-copy/")
        self.assertEqual(response.status_code, 200)
        robots = BeautifulSoup(response.content, "html.parser").select_one('meta[name="robots"]')
        directives = response.get("X-Robots-Tag", "") + (robots.get("content", "") if robots else "")
        self.assertIn("noindex", directives)

    def test_newsletter_action_has_noindex_header_and_no_canonical(self):
        subscription = NewsletterSubscription.objects.create(
            site=self.site, email="reader@example.org", language="cs",
        )
        response = self.client.get(f"/cs/newsletter/confirm/{subscription.confirmation_token}/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("noindex", response["X-Robots-Tag"])
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        self.assertIsNone(BeautifulSoup(response.content, "html.parser").select_one('link[rel="canonical"]'))

    def test_password_form_is_noindex(self):
        PageViewRestriction.objects.create(
            page=self.public_page, restriction_type=PageViewRestriction.PASSWORD, password="private-test-password",
        )
        response = self.client.get("/public/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Robots-Tag"], "noindex")

    def html(self, path, **request_options):
        response = self.client.get(path, **request_options)
        self.assertEqual(response.status_code, 200, path)
        return BeautifulSoup(response.content, "html.parser")

    @staticmethod
    def canonical(document):
        return document.select_one('link[rel="canonical"]')["href"]

    @staticmethod
    def alternates(document):
        return {link["hreflang"]: link["href"] for link in document.select('link[rel="alternate"][hreflang]')}
