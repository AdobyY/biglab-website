import uuid

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


def mark_previous_publications(apps, schema_editor):
    db = schema_editor.connection.alias
    news = apps.get_model("home", "NewsPage").objects.using(db)
    editions = apps.get_model("home", "NewsletterEdition").objects.using(db)
    previous = news.filter(alias_of__isnull=True).filter(models.Q(live=True) | models.Q(first_published_at__isnull=False))
    editions.bulk_create([editions.model(news_id=pk) for pk in previous.values_list("pk", flat=True)])


class Migration(migrations.Migration):
    dependencies = [
        ("home", "0032_research_publication_topics"),
    ]

    operations = [
        migrations.AddField(
            model_name="newspage",
            name="newsletter_category",
            field=models.CharField(
                choices=[("general", "General news"), ("publication", "Publication announcement")],
                default="general",
                help_text="Select Publication announcement to also email subscribers who chose publications only. "
                          "Each language version is emailed the first time it is published.",
                max_length=11,
            ),
        ),
        migrations.CreateModel(
            name="NewsletterSubscription",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("email", models.EmailField(max_length=254)),
                ("language", models.CharField(choices=[("cs", "Čeština"), ("en", "English")], max_length=2)),
                ("publications_only", models.BooleanField(default=False)),
                ("confirmation_token", models.UUIDField(default=uuid.uuid4, editable=False, null=True, unique=True)),
                ("confirmation_requested_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("confirmed_at", models.DateTimeField(blank=True, null=True)),
                ("unsubscribe_token", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("site", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="wagtailcore.site")),
            ],
            options={
                "indexes": [models.Index(fields=["site", "language", "confirmed_at"], name="newsletter_audience_idx")],
                "constraints": [models.UniqueConstraint(fields=("site", "email"), name="newsletter_site_email_unique")],
            },
        ),
        migrations.CreateModel(
            name="NewsletterEdition",
            fields=[("news", models.OneToOneField(
                on_delete=django.db.models.deletion.CASCADE, primary_key=True, serialize=False, to="home.newspage",
            ))],
        ),
        migrations.CreateModel(
            name="NewsletterDelivery",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("available_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("sent_at", models.DateTimeField(blank=True, null=True)),
                ("cancelled_at", models.DateTimeField(blank=True, null=True)),
                ("attempts", models.PositiveIntegerField(default=0)),
                ("news", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to="home.newspage",
                )),
                ("subscription", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, to="home.newslettersubscription",
                )),
            ],
            options={
                "indexes": [models.Index(
                    fields=["available_at"], condition=models.Q(sent_at__isnull=True, cancelled_at__isnull=True),
                    name="newsletter_pending_idx",
                )],
                "constraints": [
                    models.UniqueConstraint(fields=("subscription", "news"), name="newsletter_news_delivery_unique"),
                    models.UniqueConstraint(
                        fields=("subscription",), condition=models.Q(news__isnull=True),
                        name="newsletter_confirmation_delivery_unique",
                    ),
                ],
            },
        ),
        migrations.RunPython(mark_previous_publications, migrations.RunPython.noop),
    ]
