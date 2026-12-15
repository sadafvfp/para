from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("payesh", "0071_phmeter"),
    ]

    operations = [
        migrations.AddField(
            model_name="deviceinfo",
            name="interpolate",
            field=models.BooleanField(default=True),
        ),
    ]
