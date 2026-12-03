"""Research destinations reuse editorial sections and preserve publication data."""
from datetime import date, timedelta
from importlib import import_module
import json
from types import SimpleNamespace

from bs4 import BeautifulSoup
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import RequestFactory, SimpleTestCase
from django.utils import timezone
from wagtail.models import Locale, Page, PageViewRestriction, Site
from wagtail.test.utils import WagtailPageTestCase

from home.models import ContentPage, HomePage, InterfaceText, ProjectPage, ProjectsIndexPage, Publication, SciencePage


class ResearchCollectionTests(WagtailPageTestCase):
    def setUp(self):
        self.home = Page.get_first_root_node().add_child(instance=HomePage(title="Lab"))
        self.research = self.home.add_child(instance=SciencePage(title="Research", slug="science"))
        self.research.sections = [
            ("publications", {"is_visible": True, "title": "Our papers", "intro": "<p>Editorial introduction.</p>"}),
            ("project_list", {"is_visible": False, "status": "finished"}),
        ]
        self.research.save_revision().publish()
        Site.objects.update_or_create(hostname="localhost", defaults={"root_page": self.home, "is_default_site": True})

    def get_collection(self, suffix="publications/", query=""):
        response = self.client.get(self.research.url + suffix + query)
        self.assertEqual(response.status_code, 200)
        return BeautifulSoup(response.content, "html.parser")

    def test_separate_destinations_reuse_custom_copy_and_live_snippets(self):
        Publication.objects.create(title="Latest paper", authors="Team", year=2026, locale=self.home.locale)
        soup = self.get_collection()
        self.assertEqual(soup.select_one("main h1").get_text(), "Our papers")
        self.assertEqual(soup.title.get_text().strip(), "Our papers — BIG Lab")
        self.assertEqual(len(soup.select("main h1")), 1)
        self.assertIn("Editorial introduction.", soup.select_one("main").get_text())
        self.assertIn("Latest paper", soup.select_one("main").get_text())
        self.assertTrue(soup.select_one('link[rel="canonical"]')["href"].endswith("/science/publications/"))
        self.assertEqual(soup.select_one('.breadcrumbs [aria-current="page"]').get_text(strip=True), "Our papers")
        self.assertEqual(self.client.get(self.research.url + "collaboration/").status_code, 404)

    def test_visibility_controls_navigation_and_routing_together(self):
        self.assertEqual(self.client.get(self.research.url + "finished-projects/").status_code, 404)
        self.research.sections[0].value["is_visible"] = False
        self.research.save_revision().publish()
        self.assertEqual(self.client.get(self.research.url + "publications/").status_code, 404)
        landing = BeautifulSoup(self.client.get(self.research.url).content, "html.parser")
        self.assertFalse(landing.select('a[href$="/publications/"]'))
        self.research.sections[1].value["is_visible"] = True
        self.research.save_revision().publish()
        projects = self.home.add_child(instance=ProjectsIndexPage(title="Projects", slug="projects"))
        projects.add_child(instance=ProjectPage(title="Ongoing research", end_date=timezone.localdate() + timedelta(days=1)))
        self.assertEqual(self.client.get(self.research.url + "finished-projects/").status_code, 404)
        projects.add_child(instance=ProjectPage(title="Finished research", end_date=timezone.localdate() - timedelta(days=1)))
        finished = self.get_collection("finished-projects/").select_one("main").get_text()
        self.assertIn("Finished research", finished)
        self.assertNotIn("Ongoing research", finished)

    def test_language_switch_and_metadata_keep_the_same_collection(self):
        cs, _ = Locale.objects.get_or_create(language_code="cs")
        home_cs = self.home.copy_for_translation(cs)
        home_cs.save_revision().publish()
        research_cs = self.research.copy_for_translation(cs)
        research_cs.save_revision().publish()
        soup = self.get_collection(query="?design=2")
        expected = research_cs.url + "publications/"
        self.assertEqual(soup.select_one('.language-options a[lang="cs"]')["href"], expected)
        self.assertTrue(soup.select_one('link[hreflang="cs"]')["href"].endswith(expected))
        self.assertEqual(self.client.get(expected).status_code, 200)

    def test_language_switch_translates_an_open_topic_and_keeps_index_metadata(self):
        cs, _ = Locale.objects.get_or_create(language_code="cs")
        self.home.copy_for_translation(cs).save_revision().publish()
        research_cs = self.research.copy_for_translation(cs)
        research_cs.save_revision().publish()
        school = self.research.add_child(instance=ContentPage(title="School environment", slug="school-environment"))
        school_cs = school.copy_for_translation(cs)
        school_cs.title = "Školní prostředí"
        school_cs.slug = "skolni-prostredi"
        school_cs.save_revision().publish()

        soup = BeautifulSoup(self.client.get(self.research.topic_url(school)).content, "html.parser")
        destination = research_cs.topic_url(school_cs)
        switch = soup.select_one('.language-options a[lang="cs"]')
        self.assertEqual(switch["href"], destination)
        self.assertEqual(switch["data-language-index-url"], research_cs.url)
        self.assertTrue(soup.select_one('link[rel="canonical"]')["href"].endswith(self.research.url))
        self.assertTrue(soup.select_one('link[hreflang="cs"]')["href"].endswith(research_cs.url))
        self.assertEqual(
            json.loads(soup.select_one("#research-topic-translations").string),
            {f"section-{school.pk}": {"cs": destination}},
        )

        index = BeautifulSoup(self.client.get(self.research.url).content, "html.parser")
        self.assertEqual(index.select_one('.language-options a[lang="cs"]')["href"], research_cs.url)
        self.assertIsNotNone(index.select_one("#research-topic-translations"))
        translated = BeautifulSoup(self.client.get(destination).content, "html.parser")
        self.assertIsNotNone(translated.select_one(f"details#section-{school_cs.pk}[open]"))
        self.assertEqual(translated.select_one('.language-options a[lang="en"]')["href"], self.research.topic_url(school))

    def test_empty_builder_uses_the_existing_editor_defaults(self):
        self.research.sections = []
        self.research.save_revision().publish()
        self.get_collection()
        self.assertEqual(self.client.get(self.research.url + "collaboration/").status_code, 404)
        self.assertEqual(self.client.get(self.research.url + "finished-projects/").status_code, 404)

    def test_selected_topic_opens_with_its_publications_and_catalogue_stays_bibliographic(self):
        school = self.research.add_child(instance=ContentPage(title="School Environment", slug="school-environment"))
        networks = self.research.add_child(instance=ContentPage(title="Social Networks", slug="social-networks"))
        school_only = Publication.objects.create(
            title="School paper", authors="Team", year=2026, locale=self.home.locale,
            doi_or_url="https://doi.org/10.1234/schools", research_summary="Short school summary.", research_topics=[school],
            journal_or_publisher="Journal of School Research", journal_details="2(4), 20–41",
            publication_type="Peer-reviewed scientific article",
        )
        Publication.objects.create(
            title="Networks paper", authors="Team", year=2027, locale=self.home.locale,
            doi_or_url="https://doi.org/10.1234/networks", research_summary="Short networks summary.",
            research_topics=[school, networks],
        )
        Publication.objects.create(title="Untagged paper", authors="Team", year=2025, locale=self.home.locale)

        soup = BeautifulSoup(self.client.get(self.research.topic_url(school)).content, "html.parser")
        school_section = soup.select_one(f"details#section-{school.pk}[open]")
        networks_section = soup.select_one(f"details#section-{networks.pk}:not([open])")
        self.assertEqual(
            [title.get_text(strip=True) for title in school_section.select(".publication-title")],
            ["Networks paper", "School paper"],
        )
        self.assertEqual([title.get_text(strip=True) for title in networks_section.select(".publication-title")], ["Networks paper"])
        self.assertIn("Short school summary.", school_section.get_text())
        self.assertIn("Journal of School Research, 2(4), 20–41", school_section.get_text())
        self.assertEqual(school_section.select_one(f'a[href="{school_only.doi_or_url}"]').get_text(), "School paper")

        catalogue = self.get_collection()
        self.assertEqual(
            [title.get_text(strip=True) for title in catalogue.select(".publication-title")],
            ["Networks paper", "School paper", "Untagged paper"],
        )
        self.assertNotIn("Peer-reviewed scientific article", catalogue.select_one("main").get_text())
        self.assertNotIn("2(4), 20–41", catalogue.select_one("main").get_text())
        self.assertFalse(catalogue.select(".publication-research-summary"))

    def test_bibliography_uses_first_publication_date_within_each_citation_year(self):
        topic = self.research.add_child(instance=ContentPage(title="School environment", slug="school-environment"))
        older = Publication.objects.create(
            title="A February article", authors="Team", locale=self.home.locale, year=2026,
            published_on=date(2026, 2, 23), research_topics=[topic],
        )
        newer = Publication.objects.create(
            title="B June article", authors="Team", locale=self.home.locale, year=2026,
            published_on=date(2026, 6, 29), research_topics=[topic],
        )
        Publication.objects.bulk_create([
            Publication(title=title, authors="Team", locale=self.home.locale, year=year)
            for title, year in [("Z unknown date", 2026), ("2027 article", 2027), ("A unknown date", 2026)]
        ])

        catalogue = self.get_collection()
        self.assertEqual(
            [title.get_text(strip=True) for title in catalogue.select(".publication-title")],
            ["2027 article", newer.title, older.title, "A unknown date", "Z unknown date"],
        )
        topic_page = BeautifulSoup(self.client.get(self.research.topic_url(topic)).content, "html.parser")
        self.assertEqual(
            [title.get_text(strip=True) for title in topic_page.select("details[open] .publication-title")],
            [older.title, newer.title],
        )

    def test_legacy_topic_urls_preserve_queries_and_leave_previews_and_restricted_topics_standalone(self):
        school = self.research.add_child(instance=ContentPage(title="School environment", slug="school-environment"))
        url = school.url + "?source=legacy"
        destination = f"{self.research.url}?source=legacy&topic={school.slug}#section-{school.pk}"
        self.assertRedirects(self.client.get(url), destination)

        request = RequestFactory().get(school.url)
        request.is_preview = True
        self.assertEqual(school.serve(request).status_code, 200)

        PageViewRestriction.objects.create(page=school, restriction_type=PageViewRestriction.LOGIN)
        editor = get_user_model().objects.create_superuser("topic-editor", "topic-editor@example.test", "test-password")
        self.client.force_login(editor)
        response = self.client.get(school.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'class="research-topics"')

    def test_document_migration_reorders_stock_topics_and_preserves_a_custom_localized_order(self):
        migration = import_module("home.migrations.0037_research_document_details")
        cs, _ = Locale.objects.get_or_create(language_code="cs")
        self.home.copy_for_translation(cs).save_revision().publish()
        research_cs = self.research.copy_for_translation(cs)
        research_cs.save_revision().publish()
        custom_order = tuple(reversed(migration.OLD_ORDER))
        for research, slugs in ((self.research, migration.OLD_ORDER), (research_cs, custom_order)):
            for slug in slugs:
                page = research.add_child(instance=ContentPage(title=slug.replace("-", " ").title(), slug=slug))
                page.save_revision().publish()
                if research == self.research and slug == "group-dynamics":
                    nested = page.add_child(instance=ContentPage(title="Nested page"))

        outgroup = Publication.objects.create(
            title="Outgroup paper", authors="Team", year=2026, locale=self.home.locale,
            doi_or_url="https://doi.org/10.1037/pspi0000530",
        )
        migration.apply_research_document_details(apps, SimpleNamespace(connection=connection))
        self.assertEqual(tuple(self.research.research_topics().values_list("slug", flat=True)), migration.DOCUMENT_ORDER)
        self.assertEqual(tuple(research_cs.research_topics().values_list("slug", flat=True)), custom_order)
        school = self.research.research_topics().get(slug="school-environment")
        self.assertEqual(school.title, "School environment")
        self.assertEqual(school.live_revision.content["title"], school.title)
        nested.refresh_from_db()
        self.assertEqual(nested.get_parent().slug, "group-dynamics")
        outgroup.refresh_from_db()
        self.assertEqual(outgroup.journal_details, "131(3), 444–462")

    def test_admin_can_tag_topics_when_adding_a_publication(self):
        school = self.research.add_child(instance=ContentPage(title="School Environment", slug="school-environment"))
        networks = self.research.add_child(instance=ContentPage(title="Social Networks", slug="social-networks"))
        other = self.home.add_child(instance=ContentPage(title="Other page", slug="other"))
        editor = get_user_model().objects.create_superuser("research-editor", "editor@example.test", "test-password")
        self.client.force_login(editor)
        url = "/admin/snippets/home/publication/add/?locale=en"
        data = {
            "title": "School networks", "authors": "Team", "year": 2026,
            "research_topics": [school.pk, networks.pk], "research_summary": "School networks summary.",
            "doi_or_url": "10.1234/school-networks",
        }
        self.assertEqual(self.client.post(url, {**data, "research_topics": [other.pk]}).status_code, 200)
        self.assertFalse(Publication.objects.filter(title=data["title"]).exists())
        self.assertEqual(self.client.post(url, data).status_code, 302)
        publication = Publication.objects.get(title=data["title"])
        self.assertEqual(list(publication.research_topics.order_by("path")), [school, networks])

    def test_label_migration_preserves_custom_copy_drafts_and_czech(self):
        migration = import_module("home.migrations.0026_document_research_structure")
        self.research.title = "Science"
        self.research.save_revision().publish()
        section = self.research.sections[0]
        section.value["intro"] = section.block.child_blocks["intro"].to_python("<p>Unpublished editorial work.</p>")
        draft = self.research.save_revision()
        cs, _ = Locale.objects.get_or_create(language_code="cs")
        custom = InterfaceText.objects.create(locale=self.home.locale, key="explore_science", text="Explore our work")
        old_default = InterfaceText.objects.create(locale=self.home.locale, key="science", text="Science")
        czech = InterfaceText.objects.create(locale=cs, key="science", text="Výzkum")
        migration.update_research_labels(apps, None)
        migration.update_research_labels(apps, None)
        self.research.refresh_from_db()
        draft.refresh_from_db()
        custom.refresh_from_db()
        old_default.refresh_from_db()
        czech.refresh_from_db()
        self.assertEqual(self.research.title, "Research")
        self.assertEqual(str(self.research.sections[0].value["intro"]), "<p>Editorial introduction.</p>")
        self.assertEqual(draft.content["title"], "Research")
        self.assertIn("Unpublished editorial work.", str(draft.content["sections"]))
        self.assertEqual(custom.text, "Explore our work")
        self.assertEqual(old_default.text, "Research")
        self.assertEqual(czech.text, "Výzkum")


class ResearchLabelTransformationTests(SimpleTestCase):
    def test_only_exact_old_interface_labels_change(self):
        transform = import_module("home.migrations.0026_document_research_structure").rename_sections
        source = [
            {"type": "research", "value": {"title": "Science", "intro": "<p>Network science.</p>", "link_label": "All science"}},
            {"type": "research", "value": {"title": "Our science", "link_label": "Read more"}},
            {"type": "page_links", "value": {"pages": [{"value": {"label": "Science", "page": 42}}]}},
        ]
        result, changed = transform(source)
        self.assertTrue(changed)
        self.assertEqual(result[0]["value"], {"title": "Research", "intro": "<p>Network science.</p>", "link_label": "All research"})
        self.assertEqual(result[1], source[1])
        self.assertEqual(result[2]["value"]["pages"][0]["value"], {"label": "Research", "page": 42})
        self.assertEqual(source[0]["value"]["title"], "Science")
        self.assertFalse(transform(result)[1])
