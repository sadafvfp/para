"""
Device-to-credential assignment and reassignment service.

Guarantees:
- A device has at most ONE active AQMS credential at any time.
- Every assignment/reassignment atomically updates ``AQMSDeviceConnection`` and
  appends an audit row in ``AQMSCredentialAssignmentHistory``.
- Reassigning a device immediately unpauses any ``PAUSED_AUTH`` pending
  historical hours so recovery runs automatically under the NEW credential.
"""

from __future__ import annotations

from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from ...models import (
    AQMSCredential,
    AQMSCredentialAssignmentHistory,
    AQMSDeviceConnection,
    AQMSPendingHour,
    ConnectionHealth,
    PendingHourStatus,
)


@dataclass(frozen=True)
class ReassignmentResult:
    connection: AQMSDeviceConnection
    previous_credential_id: int | None
    new_credential_id: int | None
    changed: bool
    unpaused_hours_count: int
    history_entry: AQMSCredentialAssignmentHistory | None


class AQMSCredentialAssignmentService:
    """Manages creation and atomic credential reassignment of AQMS device connections."""

    @classmethod
    def create_connection(
        cls,
        *,
        device=None,
        credential: AQMSCredential | None,
        aqms_id: int,
        aqms_name: str = "",
        data_source: str = "internal_db",
        external_source_id: str = "",
        external_station_name: str = "",
        enabled_pollutants: list[str] | None = None,
        is_active: bool = True,
        connected_at=None,
        assigned_by=None,
        reason: str = "Initial assignment",
    ) -> AQMSDeviceConnection:
        now = timezone.now()
        with transaction.atomic():
            conn = AQMSDeviceConnection(
                device=device,
                credential=credential,
                aqms_id=aqms_id,
                aqms_name=aqms_name,
                data_source=data_source,
                external_source_id=external_source_id,
                external_station_name=external_station_name,
                is_active=is_active,
                connected_at=connected_at,
                credential_assigned_at=now if credential is not None else None,
            )
            if enabled_pollutants is not None:
                conn.enabled_pollutants = list(enabled_pollutants)
            conn.full_clean()
            conn.save()

            if credential is not None:
                AQMSCredentialAssignmentHistory.objects.create(
                    connection=conn,
                    device=conn.device,
                    previous_credential=None,
                    new_credential=credential,
                    assigned_by=assigned_by,
                    reason=reason,
                )
            return conn

    @classmethod
    def reassign_credential(
        cls,
        connection_id: int,
        new_credential: AQMSCredential | None,
        *,
        assigned_by=None,
        reason: str = "",
    ) -> ReassignmentResult:
        """
        Atomically reassign ``AQMSDeviceConnection`` to ``new_credential``.

        - Locks the connection row (``select_for_update``) so concurrent
          reassignments and batch claims observe a consistent credential.
        - Closes the previous assignment history interval and opens a new one.
        - Unpauses any ``PAUSED_AUTH`` pending hours for this device if the new
          credential is usable, enabling immediate historical recovery under the
          latest assigned credential.
        """
        now = timezone.now()
        with transaction.atomic():
            conn = (
                AQMSDeviceConnection.objects.select_for_update(of=("self",))
                .select_related("device", "credential")
                .get(pk=connection_id)
            )
            prev_cred = conn.credential
            prev_cred_id = conn.credential_id
            new_cred_id = new_credential.pk if new_credential is not None else None

            if conn.is_active and new_credential is None:
                raise ValidationError(
                    {
                        "credential": (
                            "Cannot remove credential from an active AQMS connection. "
                            "Deactivate the connection first or choose another credential."
                        )
                    }
                )

            if prev_cred_id == new_cred_id:
                return ReassignmentResult(
                    connection=conn,
                    previous_credential_id=prev_cred_id,
                    new_credential_id=new_cred_id,
                    changed=False,
                    unpaused_hours_count=0,
                    history_entry=None,
                )

            # Close previous open assignment history interval(s)
            AQMSCredentialAssignmentHistory.objects.filter(
                connection=conn,
                unassigned_at__isnull=True,
            ).update(unassigned_at=now)

            conn.credential = new_credential
            conn.credential_assigned_at = now if new_credential is not None else None

            unpaused = 0
            if new_credential is not None and not new_credential.is_submission_blocked():
                unpaused = AQMSPendingHour.objects.filter(
                    connection=conn,
                    status=PendingHourStatus.PAUSED_AUTH,
                ).update(
                    status=PendingHourStatus.PENDING,
                    next_retry_at=None,
                    locked_at=None,
                    updated_at=now,
                )
                if conn.is_active and conn.connection_health == ConnectionHealth.AUTH_BLOCKED:
                    conn.connection_health = (
                        ConnectionHealth.DEGRADED
                        if unpaused > 0
                        else ConnectionHealth.UNKNOWN
                    )
                    conn.next_retry_at = None
            elif new_credential is not None and new_credential.is_submission_blocked():
                if conn.is_active:
                    conn.connection_health = ConnectionHealth.AUTH_BLOCKED

            conn.save(
                update_fields=[
                    "credential",
                    "credential_assigned_at",
                    "connection_health",
                    "next_retry_at",
                    "updated_at",
                ]
            )

            history = AQMSCredentialAssignmentHistory.objects.create(
                connection=conn,
                device=conn.device,
                previous_credential=prev_cred,
                new_credential=new_credential,
                assigned_by=assigned_by,
                reason=reason,
            )

            return ReassignmentResult(
                connection=conn,
                previous_credential_id=prev_cred_id,
                new_credential_id=new_cred_id,
                changed=True,
                unpaused_hours_count=unpaused,
                history_entry=history,
            )
