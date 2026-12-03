"""Install the bilingual research content and associate the supplied publications."""
import json
from pathlib import Path

from django.db import migrations, models
from django.db.models import F
from django.utils import timezone
from modelcluster.fields import ParentalManyToManyField
from treebeard.mp_tree import MP_Node


COPY = json.loads(Path(__file__).with_name("0032_research_copy.json").read_text(encoding="utf-8"))


def update_revision(Revision, page, db, update):
    """Keep the live and latest revision in sync when replacing familiar defaults."""
    for revision in Revision.objects.using(db).filter(pk__in={page.live_revision_id, page.latest_revision_id} - {None}):
        content = revision.content
        previous = content.copy()
        update(content)
        if content != previous:
            Revision.objects.using(db).filter(pk=revision.pk).update(content=content)


def clear_default_research_body(data, old_text):
    body = data.get("body", [])
    entries = json.loads(body) if isinstance(body, str) else body
    if len(entries) == 1 and entries[0]["type"] == "text" and entries[0]["value"] == old_text:
        data["body"] = "[]" if isinstance(body, str) else []


def install_research_copy(apps, schema_editor):
    db = schema_editor.connection.alias
    Page = apps.get_model("wagtailcore", "Page")
    Revision = apps.get_model("wagtailcore", "Revision")
    Site = apps.get_model("wagtailcore", "Site")
    ContentType = apps.get_model("contenttypes", "ContentType")
    Science = apps.get_model("home", "SciencePage")
    Content = apps.get_model("home", "ContentPage")
    Publication = apps.get_model("home", "Publication")
    TopicLink = Publication._meta.get_field("research_topics").remote_field.through

    site = Site.objects.using(db).filter(is_default_site=True).select_related("root_page").first()
    if not site:
        return
    homes = Page.objects.using(db).filter(translation_key=site.root_page.translation_key)
    home_paths = set(homes.values_list("path", flat=True))
    branches = Science.objects.using(db).filter(
        depth=site.root_page.depth + 1, locale__language_code__in=COPY["topics"],
    ).select_related("locale")
    branches = [
        branch for branch in branches if branch.path[:-MP_Node.steplen] in home_paths
    ]
    content_type, _ = ContentType.objects.using(db).get_or_create(app_label="home", model="contentpage")
    keys = {}
    for science in branches:
        language = science.locale.language_code
        for slug, (key, _, _, _, _) in COPY["topics"][language].items():
            children = Content.objects.using(db).filter(depth=science.depth + 1, path__startswith=science.path)
            existing = children.filter(slug=slug).first() or children.filter(translation_key=key).first()
            if existing:
                keys[science.translation_key, slug] = existing.translation_key

    for science in branches:
        language = science.locale.language_code
        old_intro, old_text, intro = COPY["science"][language]

        def update_science(data):
            if data.get("intro") in ("", old_intro):
                data["intro"] = intro
            clear_default_research_body(data, old_text)

        science_body = Science._meta.get_field("body")
        previous = {"intro": science.intro, "body": science_body.get_prep_value(science.body)}
        updated = previous.copy()
        update_science(updated)
        if updated != previous:
            Science.objects.using(db).filter(pk=science.pk).update(intro=updated["intro"], body=updated["body"])
        update_revision(Revision, science, db, update_science)

        topics = {}
        depth = science.depth + 1
        children = Page.objects.using(db).filter(depth=depth, path__startswith=science.path)
        topic_pages = Content.objects.using(db).filter(depth=depth, path__startswith=science.path)
        for slug, (key, old_title, old_intro, title, intro) in COPY["topics"][language].items():
            key = keys.get((science.translation_key, slug), key)
            topic = topic_pages.filter(slug=slug).first() or topic_pages.filter(translation_key=key).first()
            if topic is None:
                last = children.order_by("path").last()
                position = MP_Node._str2int(last.path[-MP_Node.steplen:]) + 1 if last else 1
                topic = Content.objects.using(db).create(
                    content_type_id=content_type.pk, locale_id=science.locale_id, translation_key=key,
                    slug=slug, title=title, draft_title=title, intro=intro, live=True,
                    depth=depth, path=MP_Node._get_path(science.path, depth, position),
                    url_path=f"{science.url_path}{slug}/", first_published_at=timezone.now(),
                )
                Page.objects.using(db).filter(pk=science.pk).update(numchild=F("numchild") + 1)
            else:
                def update_topic(data):
                    if data.get("intro") == old_intro or (not data.get("intro") and data.get("body") in (None, [], "[]")):
                        data["intro"] = intro
                    for field in ("title", "draft_title"):
                        if data.get(field) == old_title:
                            data[field] = title

                previous = {"intro": topic.intro, "body": Content._meta.get_field("body").get_prep_value(topic.body),
                            "title": topic.title, "draft_title": topic.draft_title}
                updated = previous.copy()
                update_topic(updated)
                if updated != previous:
                    Page.objects.using(db).filter(pk=topic.pk).update(title=updated["title"], draft_title=updated["draft_title"])
                    Content.objects.using(db).filter(pk=topic.pk).update(intro=updated["intro"])
                update_revision(Revision, topic, db, update_topic)
            topics[slug] = topic.pk

        for doi, localized in COPY["publications"].items():
            summary, slugs = localized[language]
            publications = Publication.objects.using(db).filter(locale_id=science.locale_id, doi_or_url=doi)
            publications.filter(research_summary="").update(research_summary=summary)
            for publication_id in publications.values_list("pk", flat=True):
                TopicLink.objects.using(db).bulk_create(
                    [TopicLink(publication_id=publication_id, contentpage_id=topics[slug]) for slug in slugs],
                    ignore_conflicts=True,
                )


class Migration(migrations.Migration):
    dependencies = [("home", "0031_contact_location_labels")]

    operations = [
        migrations.AddField(
            model_name="publication",
            name="research_summary",
            field=models.TextField(
                blank=True, help_text="A short summary in this publication entry’s language, shown under linked research topics.",
            ),
        ),
        migrations.AddField(
            model_name="publication",
            name="research_topics",
            field=ParentalManyToManyField(
                to="home.contentpage", blank=True, related_name="related_publications",
                help_text="Select the research topics where this publication belongs. These selections are only visible in the editor.",
            ),
        ),
        migrations.RunPython(install_research_copy, migrations.RunPython.noop),
    ]
