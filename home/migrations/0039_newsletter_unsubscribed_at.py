from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("home", "0038_uploaded_video")]

    operations = [
        migrations.AddField(
            model_name="newslettersubscription",
            name="unsubscribed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
