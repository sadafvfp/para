from django.core.management.base import BaseCommand
import jdatetime

from aqms.services.aqms_importer import AQMSImporter


class Command(BaseCommand):

    def handle(self, *args, **kwargs):
        hour = jdatetime.datetime.now().replace(
            minute=0,
            second=0,
            microsecond=0,
        )
        count = AQMSImporter(hour=hour, granularity=1).run()
        self.stdout.write(
            self.style.SUCCESS(f"{count} AQMS records imported for online(24)")
        )
        count = AQMSImporter(hour=hour, granularity=2).run()
        self.stdout.write(
            self.style.SUCCESS(f"{count} AQMS records imported for now(12)")
        )
