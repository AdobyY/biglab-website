"""Apply the approved December copy where the earlier supplied copy is still used."""

import json
from hashlib import sha256
from pathlib import Path

import wagtail.fields
from django.db import migrations


def fingerprint(value):
    # Match the old stock copy without rewriting independently edited paragraphs.
    serialized = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(serialized.encode()).hexdigest()


def update_milestone(item, replacements):
    milestone = item.get("value", item)
    replacement = replacements.get(fingerprint(milestone.get("text")))
    if replacement is None:
        return item
    updated = {**milestone, "text": replacement}
    return {**item, "value": updated} if "value" in item else updated


def update_body(raw, blocks, milestones):
    original = raw
    as_json = isinstance(original, str)
    if as_json:
        try:
            raw = json.loads(raw)
        except ValueError:
            return raw
    if not isinstance(raw, list):
        return original
    updated = []
    for block in raw:
        block_type = block["type"]
        value = block["value"]
        change = blocks.get(fingerprint([block_type, value]))
        if change is not None:
            updated.append({**block, "value": change["value"]})
        elif block_type == "timeline" and milestones:
            items = [update_milestone(item, milestones) for item in value["milestones"]]
            updated.append({**block, "value": {**value, "milestones": items}})
        else:
            updated.append(block)
    if updated == raw:
        return original
    return json.dumps(updated, ensure_ascii=False) if as_json else updated


def patch_fields(content, spec):
    updates = {
        name: new for name, (old, new) in spec.get("fields", {}).items()
        if name in content and fingerprint(content[name]) == old
    }
    blocks = spec.get("blocks", {})
    milestones = spec.get("milestones", {})
    if "body" in content and (blocks or milestones):
        body = content["body"]
        updated = update_body(body, blocks, milestones)
        if updated != body:
            updates["body"] = updated
    return updates


def apply_editorial_copy(apps, schema_editor):
    db = schema_editor.connection.alias
    revision_manager = apps.get_model("wagtailcore", "Revision").objects.using(db)
    copy = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))

    for spec in copy["pages"]:
        model = apps.get_model("home", spec["model"])
        matches = model.objects.using(db).filter(slug=spec["slug"], locale__language_code=spec["locale"])
        stream_field = model._meta.get_field("body")
        for page in matches.iterator():
            content = {name: getattr(page, name) for name in spec.get("fields", {})}
            content["body"] = stream_field.get_prep_value(page.body)
            updates = patch_fields(content, spec)
            if updates:
                matches.filter(pk=page.pk).update(**updates)
            active_revisions = {page.live_revision_id, page.latest_revision_id} - {None}
            for revision in revision_manager.filter(pk__in=active_revisions):
                updates = patch_fields(revision.content, spec)
                if updates:
                    revision_manager.filter(pk=revision.pk).update(content={**revision.content, **updates})

    interface_text = apps.get_model("home", "InterfaceText").objects.using(db)
    old_intro, new_intro = copy["contact_intro_cs"]
    interface_text.filter(locale__language_code="cs", key="contact_intro", text=old_intro).update(text=new_intro)

    parta_pages = apps.get_model("home", "ProjectPage").objects.using(db).filter(slug="parta")
    pages = apps.get_model("wagtailcore", "Page").objects.using(db)
    for path, depth in parta_pages.values_list("path", "depth"):
        pages.filter(path__startswith=path, depth=depth + 1, slug="results", live=True).update(
            live=False, live_revision_id=None, has_unpublished_changes=True,
        )


class Migration(migrations.Migration):
    dependencies = [("home", "0033_newsletter")]

    operations = [
        migrations.AlterField(
            model_name="personpage",
            name="card_summary",
            field=wagtail.fields.RichTextField(
                blank=True, features=["bold", "italic", "link"], verbose_name="Profile summary",
                help_text="Optional summary displayed on this person's profile.",
            ),
        ),
        migrations.RunPython(apply_editorial_copy, migrations.RunPython.noop),
    ]
