import django.core.validators
import django.db.models.deletion
from django.db import migrations, models

import para_backend.apps.device.validators


def backfill_before_constraints(apps, schema_editor):
    LatestData = apps.get_model("device", "LatestData")
    SubDevice = apps.get_model("device", "SubDevice")

    # Ensure every SubDevice has a parent and device_type before NOT NULL enforcement.
    orphan_subs = SubDevice.objects.filter(
        models.Q(parent__isnull=True) | models.Q(device_type__isnull=True)
    ).count()
    if orphan_subs:
        raise RuntimeError(
            f"Cannot migrate: {orphan_subs} SubDevice row(s) have NULL parent or device_type."
        )

    # Backfill LatestData.device from sub_device.parent so parent is always present.
    for row in LatestData.objects.filter(
        device__isnull=True, sub_device__isnull=False
    ).select_related("sub_device"):
        row.device_id = row.sub_device.parent_id
        row.save(update_fields=["device_id"])

    # Remove any corrupt LatestData rows with neither device nor sub_device.
    LatestData.objects.filter(device__isnull=True).delete()

    # Backfill NULL LatestData.status to DataStatus.PRODUCTION (0).
    LatestData.objects.filter(status__isnull=True).update(status=0)


def backfill_subdevice_category(apps, schema_editor):
    SubDevice = apps.get_model("device", "SubDevice")
    category_map = {
        "KIT": "air",
        "MULTI_GAS": "air",
    }
    for sub in SubDevice.objects.all():
        sub.category = category_map.get(sub.device_type, "air")
        sub.save(update_fields=["category"])


class Migration(migrations.Migration):

    dependencies = [
        ("device", "0008_device_unique_category_slug"),
    ]

    operations = [
        migrations.CreateModel(
            name="PHmeter",
            fields=[
                (
                    "created_datetime",
                    models.DateTimeField(verbose_name="Created Datetime"),
                ),
                (
                    "status",
                    models.PositiveSmallIntegerField(
                        choices=[(0, "Production"), (1, "Test"), (2, "Suspicious")],
                        default=0,
                        verbose_name="Status Flag",
                    ),
                ),
                (
                    "error_code",
                    models.PositiveSmallIntegerField(
                        blank=True,
                        default=None,
                        null=True,
                        verbose_name="Error Code",
                    ),
                ),
                ("is_interpolated", models.BooleanField(default=False)),
                ("device_id", models.PositiveIntegerField(verbose_name="Device ID")),
                (
                    "pk",
                    models.CompositePrimaryKey(
                        "created_datetime",
                        "device_id",
                        blank=True,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                        verbose_name="PK",
                    ),
                ),
                ("ph", models.FloatField(null=True, verbose_name="pH")),
                ("ph_min", models.FloatField(null=True, verbose_name="Minimum pH")),
                ("ph_max", models.FloatField(null=True, verbose_name="Maximum pH")),
                ("ph_avg", models.FloatField(null=True, verbose_name="Average pH")),
                (
                    "temperature",
                    models.FloatField(null=True, verbose_name="Temperature"),
                ),
                (
                    "temperature_avg",
                    models.FloatField(null=True, verbose_name="Average Temperature"),
                ),
                (
                    "temperature_min",
                    models.FloatField(null=True, verbose_name="Minimum Temperature"),
                ),
                (
                    "temperature_max",
                    models.FloatField(null=True, verbose_name="Maximum Temperature"),
                ),
            ],
            options={
                "db_table": "device_phmeter",
                "managed": False,
            },
        ),
        migrations.RemoveConstraint(
            model_name="latestdata",
            name="unique_latest_device",
        ),
        migrations.RemoveConstraint(
            model_name="latestdata",
            name="latestdata_exactly_one_owner",
        ),
        migrations.RunPython(
            backfill_before_constraints,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="device",
            name="device_type",
            field=models.CharField(
                choices=[
                    ("SAPA", "SAPA"),
                    ("OSPM", "OSPM"),
                    ("ESPS", "ESPS"),
                    ("SATA", "SATA"),
                    ("OSPL", "OSPL"),
                    ("OSPLC1", "OSPLC1"),
                    ("OPSGA", "OPSGA"),
                    ("SATA2", "SATA2"),
                    ("PHMETER", "PHMETER"),
                ],
                max_length=20,
                verbose_name="Device Type",
            ),
        ),
        migrations.AlterField(
            model_name="subdevice",
            name="device_type",
            field=models.CharField(
                choices=[("KIT", "KIT"), ("MULTI_GAS", "MULTI_GAS")],
                default="KIT",
                max_length=20,
                verbose_name="Sub Device Type",
            ),
            preserve_default=False,
        ),
        migrations.AlterModelOptions(
            name="device",
            options={"verbose_name": "Device", "verbose_name_plural": "Devices"},
        ),
        migrations.AlterModelOptions(
            name="subdevice",
            options={
                "verbose_name": "Sub Device",
                "verbose_name_plural": "Sub Devices",
            },
        ),
        migrations.AddField(
            model_name="subdevice",
            name="category",
            field=models.CharField(
                choices=[
                    ("air", "Air"),
                    ("sound", "Sound"),
                    ("stack", "Stack"),
                    ("weather", "Weather"),
                    ("water", "Water"),
                ],
                db_index=True,
                default="air",
                editable=False,
                max_length=20,
                verbose_name="Category",
            ),
            preserve_default=False,
        ),
        migrations.RunPython(
            backfill_subdevice_category,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="device",
            name="calibration_factors",
            field=models.JSONField(
                blank=True,
                null=True,
                validators=[
                    para_backend.apps.device.validators.validate_calibration_factors
                ],
                verbose_name="Calibration Factors",
            ),
        ),
        migrations.AlterField(
            model_name="device",
            name="category",
            field=models.CharField(
                choices=[
                    ("air", "Air"),
                    ("sound", "Sound"),
                    ("stack", "Stack"),
                    ("weather", "Weather"),
                    ("water", "Water"),
                ],
                db_index=True,
                editable=False,
                max_length=20,
                verbose_name="Category",
            ),
        ),
        migrations.AlterField(
            model_name="device",
            name="device_id",
            field=models.PositiveIntegerField(
                validators=[django.core.validators.MinValueValidator(1)],
                verbose_name="Device ID",
            ),
        ),
        migrations.AlterField(
            model_name="device",
            name="latitude",
            field=models.FloatField(
                blank=True,
                null=True,
                validators=[
                    django.core.validators.MinValueValidator(-90.0),
                    django.core.validators.MaxValueValidator(90.0),
                ],
                verbose_name="Latitude",
            ),
        ),
        migrations.AlterField(
            model_name="device",
            name="longitude",
            field=models.FloatField(
                blank=True,
                null=True,
                validators=[
                    django.core.validators.MinValueValidator(-180.0),
                    django.core.validators.MaxValueValidator(180.0),
                ],
                verbose_name="Longitude",
            ),
        ),
        migrations.AlterField(
            model_name="latestdata",
            name="device",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="latest_data",
                to="device.device",
            ),
        ),
        migrations.AlterField(
            model_name="latestdata",
            name="granularity",
            field=models.PositiveSmallIntegerField(
                choices=[
                    (0, "Online"),
                    (1, "Hourly"),
                    (2, "Daily"),
                    (12, "12 Hours"),
                    (20, "Daily Temperature"),
                    (24, "24 Hours"),
                ],
                verbose_name="Granularity",
            ),
        ),
        migrations.AlterField(
            model_name="latestdata",
            name="status",
            field=models.PositiveSmallIntegerField(
                choices=[(0, "Production"), (1, "Test"), (2, "Suspicious")],
                default=0,
            ),
        ),
        migrations.AlterField(
            model_name="latestdata",
            name="sub_device",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="latest_data",
                to="device.subdevice",
            ),
        ),
        migrations.AlterField(
            model_name="subdevice",
            name="calibration_factors",
            field=models.JSONField(
                blank=True,
                null=True,
                validators=[
                    para_backend.apps.device.validators.validate_calibration_factors
                ],
                verbose_name="Calibration Factors",
            ),
        ),
        migrations.AlterField(
            model_name="subdevice",
            name="parent",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="sub_devices",
                to="device.device",
                verbose_name="Parent Device",
            ),
        ),
        migrations.AddConstraint(
            model_name="latestdata",
            constraint=models.UniqueConstraint(
                condition=models.Q(("sub_device__isnull", True)),
                fields=("device", "status", "granularity"),
                name="unique_latest_device",
            ),
        ),
        migrations.AddConstraint(
            model_name="subdevice",
            constraint=models.UniqueConstraint(
                fields=("parent", "device_type"),
                name="unique_subdevice_parent_type",
            ),
        ),
        migrations.AlterModelTable(
            name="esps",
            table="device_esps",
        ),
        migrations.AlterModelTable(
            name="espsdaily",
            table="daily_esps",
        ),
        migrations.AlterModelTable(
            name="espshourly",
            table="hourly_esps",
        ),
        migrations.AlterModelTable(
            name="ospl",
            table="device_ospl",
        ),
        migrations.AlterModelTable(
            name="ospm",
            table="device_ospm",
        ),
        migrations.AlterModelTable(
            name="ospmdaily",
            table="daily_ospm",
        ),
        migrations.AlterModelTable(
            name="ospmhourly",
            table="hourly_ospm",
        ),
        migrations.AlterModelTable(
            name="sapa",
            table="device_sapa",
        ),
        migrations.AlterModelTable(
            name="sapadaily",
            table="daily_sapa",
        ),
        migrations.AlterModelTable(
            name="sapahourly",
            table="hourly_sapa",
        ),
        migrations.AlterModelTable(
            name="sata",
            table="device_sata",
        ),
        migrations.AlterModelTable(
            name="sata2",
            table="device_sata2",
        ),
        migrations.DeleteModel(
            name="DeviceType",
        ),
        migrations.DeleteModel(
            name="SubDeviceType",
        ),
    ]
