from django.core.management.base import BaseCommand
from django.db import transaction

from para_backend.apps.aqms.models import AQMSCredential


class Command(BaseCommand):
    help = (
        "Re-encrypt all stored AQMSCredential secrets under the current primary "
        "PARA_BACKEND_AQMS_ENCRYPTION_KEY (zero-downtime key rotation)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--key-version",
            type=int,
            default=None,
            help="Optional integer key version to stamp on rotated credentials.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate decryption and rotation without saving changes to the database.",
        )

    def handle(self, *args, **options):
        key_version = options["key_version"]
        dry_run = options["dry_run"]
        rotated_count = 0

        with transaction.atomic():
            for cred in AQMSCredential.objects.select_for_update().order_by("id"):
                new_ver = (
                    key_version
                    if key_version is not None
                    else cred.encryption_key_version + 1
                )
                changed = cred.rotate_encrypted_fields(new_version=new_ver)
                if changed:
                    rotated_count += 1
                    if not dry_run:
                        cred.save(
                            update_fields=[
                                "password_encrypted",
                                "aes_key_encrypted",
                                "aes_iv_encrypted",
                                "encryption_key_version",
                                "updated_at",
                            ]
                        )
            if dry_run:
                transaction.set_rollback(True)

        prefix = "[DRY RUN] " if dry_run else ""
        self.stdout.write(
            self.style.SUCCESS(
                f"{prefix}Successfully rotated encryption keys for {rotated_count} AQMS credential(s)."
            )
        )
