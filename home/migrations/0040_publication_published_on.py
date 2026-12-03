from datetime import date

from django.db import migrations, models


def backfill_publication_dates(apps, schema_editor):
    publications = apps.get_model("home", "Publication").objects.using(schema_editor.connection.alias)
    dates_by_doi = {
        "https://doi.org/10.1037/amp0001662": date(2026, 2, 23),
        "https://doi.org/10.1037/pspi0000530": date(2026, 6, 29),
    }
    for doi, published_on in dates_by_doi.items():
        publications.filter(doi_or_url=doi, published_on__isnull=True).update(published_on=published_on)


class Migration(migrations.Migration):
    dependencies = [("home", "0039_newsletter_unsubscribed_at")]
    operations = [
        migrations.AddField(
            model_name="publication",
            name="published_on",
            field=models.DateField(
                blank=True, null=True, verbose_name="First published on",
                help_text="Optional. Enter the first publication date to order articles with the same citation year in the bibliography.",
            ),
        ),
        migrations.RunPython(backfill_publication_dates, migrations.RunPython.noop),
    ]
