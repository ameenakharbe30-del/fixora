from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("HomeServices_app", "0016_users_otp_attempts_users_otp_expires_at_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="servicecatogarys",
            name="img",
            field=models.ImageField(blank=True, upload_to="catogry_imgs"),
        ),
    ]
