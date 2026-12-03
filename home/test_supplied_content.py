"""Verify the supplied site copy and the reusable timeline/import workflow."""
from datetime import date
from io import StringIO
import json
from pathlib import Path
import re
import shutil
import tempfile
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from bs4 import BeautifulSoup
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase
from wagtail.blocks import StructBlockValidationError

from home.blocks import TimelineBlock
from home.content_snapshot import load_bundle, import_bundle
from home.models import ContactSettings, ContentPage, PersonPage
from wagtail.models import Site


DOCUMENT = Path(__file__).parent / "seed_assets/supplied/CONTENT.docx"
AUDIENCE_PARAGRAPHS = {
    "for-schools": {
        "en": list(range(359, 378)),
        "cs": [317, 318, 319, 322, 323, 324, 327, 328, 329, 331, 332, 333, 334,
               339, 340, 342, 343, 344, 345, 347, 348, 349, 350, 351, 353],
    },
    "for-parents": {
        "en": [419, 421, 423, 424, 426, 427, 429, 430, 431, 432, 434, 436, 438, 439],
        "cs": [383, 385, 387, 390, 391, 393, 395, 396, 398, 399, 400, 401, 402,
               404, 405, 406, 407, 410, 411, 413, 415],
    },
    "for-students": {
        "en": [473, 475, 477, 478, 480, 481, 483, 485, 486],
        "cs": [445, 447, 448, 451, 452, 454, 456, 458, 459, 460, 461, 464, 465, 466, 467],
    },
}


def read_source():
    with ZipFile(DOCUMENT) as document:
        return ET.fromstring(document.read("word/document.xml")).findall(
            ".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}body//"
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"
        )


def normalize(value):
    return re.sub(r"\s+", " ", value).strip()


def source_text(paragraph):
    text = normalize(re.sub(r"\[[^\]]*\]", "", "".join(paragraph.itertext())))
    return text.replace("people.He", "people. He").replace("podporu studentu a", "podporu studentů a")


def content_text(value):
    if isinstance(value, dict):
        return " ".join(content_text(child) for child in value.values())
    if isinstance(value, list):
        return " ".join(content_text(child) for child in value)
    if isinstance(value, str):
        if "<" not in value:
            return value
        rich_text = BeautifulSoup(value, "html.parser")
        for block in rich_text.select("p, li, h2, h3"):
            block.append(" ")
        return rich_text.get_text()
    return ""


class SuppliedContentTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.data, _ = load_bundle()
        cls.paragraphs = read_source()

    def test_legacy_snapshot_retains_network_position_and_reuses_contact_translations(self):
        data = json.loads(json.dumps(self.data))
        data["version"] = 1
        homes = [page for page in data["pages"] if page["model"] == "home.homepage"]
        contact_ids = {}
        for home in homes:
            contact = next(page for page in data["pages"] if page["parent"] == home["id"] and page["fields"]["slug"] == "contact")
            contact_ids[home["locale"]] = contact["id"]
            contact["fields"]["show_in_menus"] = False
            home["fields"]["sections"].insert(1, {"type": "financing", "value": {"anchor": "funding", "is_visible": True}})
            home["fields"]["sections"].extend(contact["fields"]["sections"])
            home["fields"]["show_contact_section"] = True
        with tempfile.TemporaryDirectory() as directory:
            shutil.copytree(Path(__file__).parent / "seed_content/assets", Path(directory) / "assets")
            Path(directory, "content.json").write_text(json.dumps(data), encoding="utf-8")
            data, _ = load_bundle(directory)
        for home in (page for page in data["pages"] if page["model"] == "home.homepage"):
            sections = home["fields"]["sections"]
            self.assertEqual(sections[1]["type"], "topic_network")
            self.assertEqual(sections[1]["value"]["anchor"], "funding")
            self.assertNotIn("contact", [block["type"] for block in sections])
            contacts = [page for page in data["pages"] if page["parent"] == home["id"] and page["fields"]["slug"] == "contact"]
            self.assertEqual([page["id"] for page in contacts], [contact_ids[home["locale"]]])
            self.assertTrue(contacts[0]["fields"]["show_in_menus"])

    def test_bilingual_pages_contacts_visibility_and_news_dates(self):
        for code in ('en', 'cs'):
            pages = [p for p in self.data['pages'] if p['locale'] == code]
            team = [p for p in pages if p['model'] == 'home.personpage']
            self.assertEqual(len(team), 8)
            self.assertTrue(all(p['fields']['email'] for p in team))
            self.assertIsNone(next(p for p in team if p['fields']['slug']=='adela-frankova')['fields']['portrait'])
            news = [p for p in pages if p['model'] == 'home.newspage']
            self.assertEqual(len(news), 6)
            self.assertEqual(max(p['fields']['date'] for p in news), '2026-09-24')
            for slug in ('about-the-project','for-schools','for-parents','for-students','timeline'):
                self.assertTrue(next(p for p in pages if p['fields']['slug']==slug)['live'])
            self.assertFalse(next(p for p in pages if p['fields']['slug']=='results')['live'])
            self.assertFalse(any(s['value']['is_visible'] for p in pages for s in p['fields']['sections']
                                 if s['type']=='project_list' and s['value']['status']=='finished'))
        contact = next(s['fields'] for s in self.data['settings'] if s['model']=='home.contactsettings')
        self.assertEqual(contact['email'], 'biglab@muni.cz')
        self.assertIn('2.53', contact['address'])
        self.assertIn('218/10', contact['address'])
        for snippet in self.data['snippets']:
            if snippet['model']=='home.publication':
                self.assertEqual(snippet['fields']['publication_type'], '')

    def test_prose_and_headings_are_on_their_intended_pages_in_each_language(self):
        targets = {
            "homepage": {"en": [40, 41, 44, 45, 47], "cs": [27, 28, 31, 32, 34]},
            "petra-palickova": {"en": [65], "cs": [59]},
            "michaela-krystofova": {"en": [76], "cs": [70]},
            "adela-frankova": {"en": [88], "cs": [82]},
            "olesja-nyjherova": {"en": [100], "cs": [94]},
            "utku-caybas": {"en": [106], "cs": [104]},
            "ching-ting-ang": {"en": [117], "cs": [116]},
            "tibor-zingora": {"en": [122], "cs": [121]},
            "zhe-dong": {"en": [128], "cs": [127]},
            "research-meeting-with-satis-lab": {"en": [145, 146, 148], "cs": [138, 139, 141]},
            "tibor-zingora-interview": {"en": [155, 156], "cs": [152, 153]},
            "new-team-members": {"en": [161, 162], "cs": [158, 159]},
            "eusn2026": {"en": [166, 167], "cs": [163, 164]},
            "ching-ting-ang-joins": {"en": [174, 175], "cs": [171, 172]},
            "parta-pilot-school": {"en": [181, 182], "cs": [178, 179]},
            "development-and-spread": {"en": [242, 243], "cs": [194, 195]},
            "group-dynamics": {"en": [250, 251], "cs": [202, 203]},
            "social-networks": {"en": [256, 257], "cs": [208, 209]},
            "social-influence": {"en": [265, 266], "cs": [216, 217]},
            "segregation-and-prejudice": {"en": [273, 274], "cs": [224, 225]},
            "school-environment": {"en": [279, 280], "cs": [230, 231]},
            "timeline": {"en": [509, 511, 513, 515], "cs": [490, 492, 494, 496]},
            **AUDIENCE_PARAGRAPHS,
        }
        for slug, languages in targets.items():
            for code, indices in languages.items():
                page = next(p for p in self.data["pages"] if p["locale"] == code and (
                    p["model"] == "home.homepage" if slug == "homepage" else p["fields"]["slug"] == slug
                ))
                actual = normalize(content_text(page["fields"])).casefold()
                for index in indices:
                    expected = re.sub(r"\s+\d{1,2}\.\d{1,2}\.\d{4}$", "", source_text(self.paragraphs[index]))
                    expected = expected.replace("levels.These", "levels. These")
                    with self.subTest(page=slug, locale=code, paragraph=index):
                        self.assertIn(expected.casefold(), actual)

    def test_timeline_milestones_match_both_languages(self):
        for code, indices in [("en", range(519, 526)), ("cs", range(500, 507))]:
            page = next(p for p in self.data["pages"] if p["locale"] == code and p["fields"]["slug"] == "timeline")
            milestones = next(b["value"]["milestones"] for b in page["fields"]["body"] if b["type"] == "timeline")
            for milestone, index in zip(milestones, indices, strict=True):
                period, description = source_text(self.paragraphs[index]).split(":", 1)
                self.assertEqual(milestone["period"].casefold(), period.casefold())
                for sentence in description.split(";"):
                    self.assertIn(normalize(sentence), normalize(content_text(milestone["text"])))

    def test_audience_tree_matches_document_order(self):
        for code in ('en','cs'):
            about = next(p for p in self.data['pages'] if p['locale']==code and p['fields']['slug']=='about-the-project')
            self.assertEqual([p['fields']['slug'] for p in self.data['pages'] if p['parent']==about['id']],
                             ['for-schools','for-parents','for-students'])

    def test_people_and_shared_records_match_the_document(self):
        people = {
            "petra-palickova": (64, 58, 67), "michaela-krystofova": (75, 69, 78),
            "adela-frankova": (87, 81, 90), "olesja-nyjherova": (99, 93, 102),
            "ching-ting-ang": (114, 113, 119), "utku-caybas": (None, None, 108),
            "tibor-zingora": (None, None, 124), "zhe-dong": (None, None, 130),
        }
        for code in ("en", "cs"):
            for slug, (en_role, cs_role, email) in people.items():
                fields = next(p["fields"] for p in self.data["pages"] if p["locale"] == code and p["fields"]["slug"] == slug)
                self.assertEqual(fields["email"], source_text(self.paragraphs[email]).removeprefix("Email: "))
                role = en_role if code == "en" else cs_role
                if role:
                    name, role_text = source_text(self.paragraphs[role]).rsplit(" (", 1)
                    self.assertEqual(fields["title"], name)
                    self.assertEqual(fields["role"].casefold(), role_text.removesuffix(")").casefold())
                elif slug == "tibor-zingora":
                    self.assertEqual(fields["role"].casefold(), "head" if code == "en" else "vedoucí")

            snippets = [record["fields"] for record in self.data["snippets"] if record["fields"]["locale"]["locale"] == code]
            publications = [fields for fields in snippets if "doi_or_url" in fields]
            summaries = [246, 248] if code == "en" else [198, 200]
            first_published = ["2026-02-23", "2026-06-29"]
            for (title, authors, journal), summary, published_on in zip(
                [(303, 304, 305), (308, 309, 310)], summaries, first_published, strict=True,
            ):
                fields = next(p for p in publications if p["title"] == source_text(self.paragraphs[title]))
                self.assertEqual(fields["authors"], source_text(self.paragraphs[authors]))
                self.assertEqual(fields["journal_or_publisher"], source_text(self.paragraphs[journal]))
                self.assertEqual(fields["year"], 2026)
                self.assertEqual(fields["published_on"], published_on)
                self.assertTrue(fields["doi_or_url"].startswith("https://doi.org/"))
                self.assertEqual(normalize(content_text(fields["research_summary"])), source_text(self.paragraphs[summary]))

            contact_intro = next(fields["text"] for fields in snippets if fields.get("key") == "contact_intro")
            self.assertEqual(contact_intro, source_text(self.paragraphs[546 if code == "en" else 535]))

    def test_check_uses_no_database_and_reports_broken_references(self):
        output = StringIO()
        call_command('seed_biglab', check=True, stdout=output)
        self.assertIn(f"{len(self.data['pages'])} pages", output.getvalue())
        data = json.loads(json.dumps(self.data))
        data['pages'][0]['fields']['hero_image'] = {'ref':'wagtailimages.image','id':999999}
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, 'content.json').write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaisesMessage(CommandError, 'Invalid content snapshot'):
                load_bundle(directory)


class SuppliedStructureRenderingTests(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        media = self.settings(MEDIA_ROOT=Path(directory.name) / 'media')
        media.enable()
        self.addCleanup(media.disable)
        import_bundle()

    def test_news_lists_are_newest_first_and_preserve_article_media(self):
        for prefix, news_path in [('', '/news/'), ('/cs', '/cs/novinky/')]:
            czech = prefix == '/cs'
            archive = BeautifulSoup(self.client.get(news_path).content, 'html.parser')
            cards = archive.select('.news-list-item')
            self.assertEqual(len(cards), 6)
            dates = [card.select_one("time[datetime]")["datetime"] for card in cards]
            self.assertEqual(dates, sorted(dates, reverse=True))
            self.assertEqual(
                archive.select_one('time[datetime="2026-08-15"]').get_text(strip=True),
                '15. srpna 2026' if czech else '15 August 2026',
            )
            self.assertEqual(len(archive.select('.news-thumbnail')), 2)
            self.assertEqual(len(archive.select('.news-thumbnail img')), 2)
            self.assertFalse(archive.select('.news-thumbnail--placeholder'))
            for index, card in enumerate(cards):
                link = card.select_one('h2 a')['href']
                detail = BeautifulSoup(self.client.get(link).content, 'html.parser')
                self.assertEqual(detail.select_one('.article-date')['datetime'], dates[index])
                self.assertEqual(detail.select_one('.article-date').get_text(strip=True), card.time.get_text(strip=True))
                self.assertLessEqual(len(card.select_one('.news-excerpt').text.split()), 33)
                if card.select_one('.news-thumbnail img'):
                    self.assertEqual(detail.select_one('.article-image img')['alt'], detail.select_one('main h1').get_text())
                if index > 0:
                    newer = 'Novější článek' if czech else 'Newer article'
                    previous = 'Předchozí' if czech else 'Previous'
                    expected = previous if dates[index - 1] == dates[index] else newer
                    self.assertEqual(detail.select_one('.page-navigation a[rel="prev"] span').get_text(strip=True), expected)
                if index + 1 < len(cards):
                    older = 'Starší článek' if czech else 'Older article'
                    following = 'Další' if czech else 'Next'
                    expected = following if dates[index + 1] == dates[index] else older
                    self.assertEqual(detail.select_one('.page-navigation a[rel="next"] span').get_text(strip=True), expected)
            parta = BeautifulSoup(self.client.get(prefix + '/parta/').content, 'html.parser')
            self.assertFalse(parta.select('[data-child-navigation]'))

    def test_document_navigation_and_contact_copy_in_both_languages(self):
        paragraphs = read_source()
        for code, root in [('en','/'),('cs','/cs/')]:
            response = self.client.get("/en/" if code == "en" else root)
            self.assertEqual(response.status_code, 200)
            soup = BeautifulSoup(response.content, 'html.parser')
            menu = soup.select('header .site-nav > li')
            def titles(items):
                return [item.select_one(':scope > .nav-entry > a').get_text(strip=True) for item in items]
            self.assertEqual(titles(menu), ['About us','Research','PARTA','Contact'] if code=='en' else ['O nás','Výzkum','PARTA','Kontakt'])
            self.assertEqual(titles(menu[0].select(':scope > ul > li')),
                             ['BIG lab','People','News'] if code=='en' else ['BIG lab','Lidé','Novinky'])
            self.assertEqual(titles(menu[1].select(':scope > ul > li')),
                             ['Publications'] if code=='en' else ['Publikace'])
            parta = menu[2].select(':scope > ul > li')
            self.assertEqual(titles(parta), ['About the project','Timeline'] if code=='en' else ['O projektu','Časová osa'])
            self.assertEqual(titles(parta[0].select(':scope > ul > li')),
                             ['For schools','For parents','For students'] if code=='en' else ['Pro školy','Pro rodiče','Pro studenty'])
            contact_path = menu[-1].select_one(".nav-entry > a")["href"]
            self.assertEqual(contact_path, root + "contact/")
            page = BeautifulSoup(self.client.get(contact_path).content, 'html.parser')
            self.assertEqual(page.footer, soup.footer)
            legacy = self.client.get(root + "about/")
            self.assertRedirects(legacy, ("/en/" if code == "en" else root) + "#home-sections", status_code=301, fetch_redirect_response=False)
            contact = page.select_one('.contact-surface')
            location = contact.select_one('figure')
            self.assertEqual(location.find(recursive=False).name, 'figcaption')
            self.assertIsNotNone(location.select_one('.contact-map iframe'))
            visit = source_text(paragraphs[550 if code == 'en' else 539]).split(' (', 1)[0]
            self.assertEqual(location.select_one('.contact-visit-intro').get_text(strip=True), visit)
            self.assertIsNotNone(location.figcaption.select_one('a[href*="maps/dir/"]'))
            self.assertEqual(contact.select_one('.contact-connections p').get_text(strip=True),
                             source_text(paragraphs[554 if code == 'en' else 543]))
            people_button = contact.select_one('.contact-team-link.button')
            self.assertEqual(people_button.get_text(strip=True), 'People' if code == 'en' else 'Lidé')
            self.assertEqual(people_button['href'], '/people/' if code == 'en' else '/cs/lide/')
            self.assertIsNotNone(contact.select_one('a[href="mailto:biglab@muni.cz"]'))
            address = contact.address.get_text(' ', strip=True)
            self.assertIn('Office: 2.53' if code == 'en' else 'Kancelář: 2.53', address)
            self.assertIn('218/10', address)
            self.assertIn('Faculty of Social Studies, Masaryk University' if code == 'en' else
                          'Fakulta sociálních studií Masarykovy univerzity', address)
            self.assertIn('Czech Republic' if code == 'en' else 'Česká republika', address)
            self.assertEqual(page.select_one('.footer-contact address').get_text(' ', strip=True), address)
            self.assertIsNotNone(contact.select_one('iframe'))

    def test_shared_address_stays_editable_without_changing_contact_copy(self):
        settings = ContactSettings.for_site(Site.objects.get(is_default_site=True))
        settings.address = 'Updated campus address\nFaculty of Social Studies, Masaryk University Annex\nOffice 9.99'
        settings.save()
        for root in ('/','/cs/'):
            document = BeautifulSoup(self.client.get(root + 'contact/').content, 'html.parser')
            contact = document.select_one('.contact-surface')
            self.assertIn('Updated campus address',contact.address.get_text())
            self.assertIn('Faculty of Social Studies, Masaryk University Annex', contact.address.get_text())
            self.assertNotIn('2.53',contact.get_text())
            self.assertIn('Office: 9.99' if root == '/' else 'Kancelář: 9.99', contact.address.get_text())
            self.assertEqual(document.select_one('.footer-contact address').get_text(), contact.address.get_text())
            map_query = parse_qs(urlsplit(contact.select_one('iframe')['src']).query)
            directions_query = parse_qs(urlsplit(contact.select_one('.contact-directions')['href']).query)
            self.assertEqual(map_query['q'], [settings.address])
            self.assertEqual(directions_query['destination'], [settings.address])

    def test_section_titles_do_not_repeat_the_page_title(self):
        for root, home_url in (("/", "/en/"), ("/cs/", "/cs/")):
            home = BeautifulSoup(self.client.get(home_url).content, "html.parser")
            self.assertIsNone(home.select_one('.updates-grid > div > h3'))
            self.assertTrue(home.select('.updates .news-list-item'))
            for suffix in ('parta/','parta/about-the-project/','contact/'):
                with self.subTest(path=root+suffix):
                    response = self.client.get(root+suffix)
                    soup = BeautifulSoup(response.content,'html.parser').select_one('main')
                    title = soup.h1.get_text(strip=True)
                    self.assertEqual(sum(h.get_text(strip=True)==title for h in soup.select('h1,h2,h3')),1)
                    for card in soup.select('.page-link-grid > a'):
                        self.assertIsNotNone(card.select_one('h2.page-link-title'))
                        self.assertTrue(card['href'])

    def test_existing_editor_contact_copy_is_not_duplicated(self):
        team = 'You can find contact information for individual team members in the section'
        page = ContentPage.objects.get(locale__language_code='en',slug='contact')
        for block in page.sections:
            if block.block_type == 'contact':
                block.value['text'] = block.block.child_blocks['text'].to_python(f'<p>{team}</p>')
        page.save()
        contact = BeautifulSoup(self.client.get(page.url).content,'html.parser').select_one('.contact-surface')
        self.assertEqual(contact.get_text(' ',strip=True).count(team),1)

    def test_audience_copy_and_buttons_render_in_both_languages(self):
        paragraphs = read_source()
        for slug, languages in AUDIENCE_PARAGRAPHS.items():
            for code, indices in languages.items():
                page = ContentPage.objects.get(locale__language_code=code, slug=slug)
                response = self.client.get(page.url)
                self.assertEqual(response.status_code, 200)
                main = BeautifulSoup(response.content, "html.parser").select_one("main")
                actual = normalize(main.get_text(" ", strip=True))
                for index in indices:
                    with self.subTest(page=page.url, paragraph=index):
                        self.assertIn(source_text(paragraphs[index]), actual)
                links = {a["href"].split("?")[0] for a in main.select("a.button[href]")}
                contact = ContentPage.objects.get(locale__language_code=code, slug="contact")
                self.assertIn(contact.url, links)
                if slug != "for-students":
                    timeline = ContentPage.objects.get(locale__language_code=code, slug="timeline")
                    self.assertIn(timeline.url, links)

    def test_people_overview_keeps_academic_titles_and_summary_on_the_profile(self):
        for code, directory in (("en", "/people/"), ("cs", "/cs/lide/")):
            person = PersonPage.objects.get(locale__language_code=code, slug="michaela-krystofova")
            person.card_summary = "<p>A short profile summary.</p>"
            person.save()
            soup = BeautifulSoup(self.client.get(directory).content, "html.parser")
            card = next(card for card in soup.select(".person-tile") if card.select_one("a")["href"] == person.url)
            self.assertEqual(card.select_one(".person-name").get_text(strip=True), "Michaela Kryštofová")
            self.assertEqual(card.select_one(".person-role").get_text(strip=True), person.role)
            self.assertNotIn("Mgr.", card.get_text())
            self.assertNotIn("A short profile summary.", card.get_text())

            profile = BeautifulSoup(self.client.get(person.url).content, "html.parser").select_one("main")
            self.assertIn("Mgr. Michaela Kryštofová", profile.get_text())
            self.assertIn("A short profile summary.", profile.get_text())


class TimelineTests(SimpleTestCase):
    def setUp(self):
        self.block = TimelineBlock()
        self.value = self.block.to_python({'title':'Timeline','current_label':'Current period','milestones':[
            {'starts_on':'2026-03-01','period':'Spring 2026','text':'<p>Preparation</p>'},
            {'starts_on':'2026-09-01','period':'Autumn 2026','text':'<p>Pilot interviews</p>'},
            {'starts_on':'2027-03-01','period':'Spring 2027','text':'<p>Questionnaire</p>'},
        ]})

    def test_current_period_advances_at_date_boundary_and_works_without_javascript(self):
        for today, expected in ((date(2026,2,28),None),(date(2026,3,1),'Spring 2026'),
                                (date(2026,11,12),'Autumn 2026'),(date(2027,3,1),'Spring 2027')):
            with self.subTest(today=today), patch('home.blocks.timezone.localdate', return_value=today):
                soup = BeautifulSoup(self.block.render(self.value), 'html.parser')
                current = soup.select('li[aria-current="step"]')
                self.assertEqual(len(current), 1 if expected else 0)
                if expected:
                    self.assertEqual(current[0].time.text, expected)
                self.assertEqual(len(soup.select('.timeline-item')), 3)

    def test_editor_rejects_duplicate_or_unsorted_dates(self):
        self.block.clean(self.value)
        for dates in (['2026-09-01','2026-03-01','2027-03-01'], ['2026-03-01']*3):
            raw = self.block.get_prep_value(self.value)
            for item, day in zip(raw['milestones'], dates):
                item['value']['starts_on'] = day
            with self.assertRaises(StructBlockValidationError):
                self.block.clean(self.block.to_python(raw))
