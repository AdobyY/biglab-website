"""Content growth must preserve the homepage and discoverable descendants."""

from bs4 import BeautifulSoup
from django.template.loader import render_to_string
from django.test import RequestFactory
from wagtail.models import Locale, Page, Site
from wagtail.test.utils import WagtailPageTestCase

from home.models import ContentPage, HomePage, ProjectPage, Publication, SciencePage


class ContentGrowthTests(WagtailPageTestCase):
    def setUp(self):
        self.home = Page.get_first_root_node().add_child(instance=HomePage(title="Growth lab"))
        self.science = self.home.add_child(instance=SciencePage(title="Science", show_in_menus=True))
        self.science.sections = [("publications", {"is_visible": True, "anchor": "papers"})]
        self.science.save()
        Site.objects.update_or_create(hostname="localhost", defaults={"root_page": self.home, "is_default_site": True})

    def render_page(self, page):
        request = RequestFactory().get(page.url or "/")
        return BeautifulSoup(render_to_string(page.get_template(request), page.get_context(request), request=request), "html.parser")

    def add_publications(self, count=100):
        Publication.objects.bulk_create([
            Publication(title=f"Paper {number:03}", authors="Research team", year=2025, locale=self.home.locale)
            for number in range(count)
        ])

    def test_homepage_omits_publications_and_research_keeps_the_complete_collection(self):
        self.add_publications()
        cs, _ = Locale.objects.get_or_create(language_code="cs")
        Publication.objects.create(title="Other language", authors="Team", year=2029, locale=cs)
        soup = self.render_page(self.home)
        self.assertFalse(soup.select("main .publication-list"))
        archive_url = self.science.url + "publications/"
        self.assertIsNotNone(soup.select_one(f"header a[href='{archive_url}']"))
        full = BeautifulSoup(self.client.get(archive_url).content, "html.parser")
        self.assertEqual(len(full.select(".publication-list > li")), 100)
        self.assertNotIn("Other language", full.get_text())
        self.assertIsNotNone(full.select_one("#papers"))
        self.assertFalse(full.select(".publication-all-link"))

    def test_newest_publication_remains_first_as_the_archive_grows(self):
        self.add_publications()
        newest = Publication.objects.create(title="New discovery", authors="Team", year=2026, locale=self.home.locale)
        response = self.client.get(self.science.url + "publications/")
        soup = BeautifulSoup(response.content, "html.parser")
        self.assertEqual(len(soup.select(".publication-list > li")), 101)
        self.assertEqual(soup.select_one(".publication-title").get_text(), newest.title)

    def test_hidden_science_collection_does_not_create_a_dead_navigation_link(self):
        self.add_publications(2)
        self.science.sections[0].value["is_visible"] = False
        self.science.save()
        self.assertFalse(self.render_page(self.home).select(f"a[href='{self.science.url}publications/']"))

    def test_deep_pages_are_reachable_in_inline_and_standalone_parents(self):
        project = self.home.add_child(instance=ProjectPage(title="PARTA", show_in_menus=True))
        chain = [project]
        for number in range(4):
            chain.append(chain[-1].add_child(instance=ContentPage(title=f"Level {number + 1}", show_in_menus=True)))
        inline = self.render_page(project)
        self.assertEqual(inline.select_one("[data-child-navigation] a")["href"], chain[2].url)
        for parent, child in zip(chain[1:-1], chain[2:]):
            soup = self.render_page(parent)
            self.assertEqual(soup.select_one("[data-child-navigation] a")["href"], child.url)
            self.assertEqual(len(soup.select("h1")), 1)
            ids = [node["id"] for node in soup.select("[id]")]
            self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(self.render_page(chain[-1]).select("[data-child-navigation]"))

    def test_local_navigation_skips_drafts_and_pages_hidden_from_menus(self):
        parent = self.home.add_child(instance=ContentPage(title="Overview"))
        child = parent.add_child(instance=ContentPage(title="Visible", show_in_menus=True))
        parent.add_child(instance=ContentPage(title="Draft", live=False, show_in_menus=True))
        parent.add_child(instance=ContentPage(title="Hidden", show_in_menus=False))
        soup = self.render_page(parent)
        links = soup.select("[data-child-navigation] a")
        self.assertEqual([link["href"] for link in links], [child.url])

    def test_inline_collection_does_not_repeat_automatic_child_links(self):
        parent = self.home.add_child(instance=ContentPage(title="Overview"))
        child = parent.add_child(instance=ContentPage(title="Details", show_in_menus=True))
        parent.sections = [("child_sections", {"is_visible": True})]
        parent.save()
        soup = self.render_page(parent)
        self.assertIsNotNone(soup.select_one(f"#section-{child.pk}"))
        self.assertFalse(soup.select("[data-child-navigation]"))

    def test_curated_cards_and_buttons_cover_only_their_own_child_links(self):
        parent = self.home.add_child(instance=ContentPage(title="Overview"))
        card = parent.add_child(instance=ContentPage(title="Card", show_in_menus=True))
        button = parent.add_child(instance=ContentPage(title="Button", show_in_menus=True))
        remaining = parent.add_child(instance=ContentPage(title="New child", show_in_menus=True))
        parent.sections = [("page_links", {"is_visible": True, "pages": [{"page": card}]})]
        parent.body = [("button", {"label": "Read details", "page": button})]
        parent.save()
        soup = self.render_page(parent)
        self.assertEqual([a['href'] for a in soup.select('[data-child-navigation] a')], [remaining.url])
        self.assertEqual(len(soup.select(f'main a[href="{card.url}"]')), 1)
        self.assertEqual(len(soup.select(f'main a[href="{button.url}"]')), 1)
        parent.sections[0].value['is_visible'] = False
        parent.save()
        soup = self.render_page(parent)
        self.assertEqual([a['href'] for a in soup.select('[data-child-navigation] a')], [card.url, remaining.url])

    def test_czech_publications_and_child_navigation_stay_in_the_czech_tree(self):
        cs, _ = Locale.objects.get_or_create(language_code="cs")
        home = self.home.copy_for_translation(cs)
        home.save_revision().publish()
        science = self.science.copy_for_translation(cs)
        science.save_revision().publish()
        Publication.objects.create(title="Studie", authors="Tým", year=2026, locale=cs)
        archive_url = science.url + "publications/"
        soup = self.render_page(home)
        link = soup.select_one(f"header a[href='{archive_url}']")
        self.assertEqual(link.get_text(), "Publikace")
        self.assertContains(self.client.get(archive_url), "Studie")
        parent = home.add_child(instance=ContentPage(title="Přehled", locale=cs))
        child = parent.add_child(instance=ContentPage(title="Podrobnosti", locale=cs, show_in_menus=True))
        soup = self.render_page(parent)
        self.assertEqual(soup.select_one("[data-child-navigation] h2").get_text(), "V této sekci")
        self.assertEqual(soup.select_one("[data-child-navigation] a")["href"], child.url)
