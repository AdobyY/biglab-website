"""Apply the supplied topic order and bibliography details to stock content."""
from django.db import migrations, models
from django.db.models.functions import Concat, Substr


OLD_ORDER = (
    "development-and-spread", "social-influence", "group-dynamics",
    "segregation-and-prejudice", "social-networks", "school-environment",
)
DOCUMENT_ORDER = (
    "development-and-spread", "group-dynamics", "social-networks",
    "social-influence", "segregation-and-prejudice", "school-environment",
)


def replace_path_prefix(pages, old, new):
    pages.filter(path__startswith=old).update(
        path=Concat(models.Value(new), Substr("path", len(old) + 1)),
    )


def reorder_stock_topics(pages, research, topics):
    if tuple(topic.slug for topic in topics) != OLD_ORDER:
        return
    target_paths = dict(zip(DOCUMENT_ORDER, (topic.path for topic in topics), strict=True))
    changes = [
        (topic.path, f"{research.path}~{index:03d}", target_paths[topic.slug])
        for index, topic in enumerate(topics) if topic.path != target_paths[topic.slug]
    ]
    # Move whole subtrees through temporary prefixes outside Treebeard's alphabet
    # so sibling paths can trade places without collisions. URLs and IDs stay intact.
    for old, temporary, _ in changes:
        replace_path_prefix(pages, old, temporary)
    for _, temporary, new in changes:
        replace_path_prefix(pages, temporary, new)


def rename_school_topic(pages, revisions, topic):
    old, new = "School Environment", "School environment"
    updates = {field: new for field in ("title", "draft_title") if getattr(topic, field) == old}
    if updates:
        pages.filter(pk=topic.pk).update(**updates)
    active_revisions = {topic.live_revision_id, topic.latest_revision_id} - {None}
    for revision in revisions.filter(pk__in=active_revisions):
        updates = {field: new for field in ("title", "draft_title") if revision.content.get(field) == old}
        if updates:
            revisions.filter(pk=revision.pk).update(content={**revision.content, **updates})


def apply_research_document_details(apps, schema_editor):
    db = schema_editor.connection.alias
    pages = apps.get_model("wagtailcore", "Page").objects.using(db)
    revisions = apps.get_model("wagtailcore", "Revision").objects.using(db)
    sites = apps.get_model("wagtailcore", "Site").objects.using(db)
    research_pages = apps.get_model("home", "SciencePage").objects.using(db)
    publications = apps.get_model("home", "Publication").objects.using(db)
    content_types = apps.get_model("contenttypes", "ContentType").objects.using(db)

    publications.filter(
        locale__language_code__in=("en", "cs"), journal_details="",
        doi_or_url="https://doi.org/10.1037/pspi0000530",
    ).update(journal_details="131(3), 444–462")

    site = sites.filter(is_default_site=True).select_related("root_page").first()
    if not site:
        return
    root = site.root_page
    parent_paths = set(pages.filter(translation_key=root.translation_key).values_list("path", flat=True))
    content_type = content_types.get(app_label="home", model="contentpage")
    for research in research_pages.filter(depth=root.depth + 1, locale__language_code__in=("en", "cs")).select_related("locale"):
        if not any(research.path.startswith(path) for path in parent_paths):
            continue
        topics = list(pages.filter(depth=research.depth + 1, path__startswith=research.path).order_by("path"))
        if any(topic.locale_id != research.locale_id or topic.content_type_id != content_type.pk for topic in topics):
            continue
        if research.locale.language_code == "en":
            school = next((topic for topic in topics if topic.slug == "school-environment"), None)
            if school:
                rename_school_topic(pages, revisions, school)
        reorder_stock_topics(pages, research, topics)


class Migration(migrations.Migration):
    dependencies = [("home", "0036_contact_document_copy")]
    operations = [
        migrations.AddField(
            model_name="publication",
            name="journal_details",
            field=models.CharField(
                blank=True, max_length=120, verbose_name="Volume, issue and pages",
                help_text="Optional citation details shown with this publication under linked research topics.",
            ),
        ),
        migrations.RunPython(apply_research_document_details, migrations.RunPython.noop),
    ]
