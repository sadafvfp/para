from __future__ import absolute_import, unicode_literals

import logging.config
import os

from celery import Celery
from celery.signals import setup_logging, task_postrun

# set the default Django settings module for the 'celery' program.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "para_backend.settings.ingestion")

from django.conf import settings  # NOQA

app = Celery("para")

# Using a string here means the worker doesn't have to serialize
# the configuration object to child processes.
# - namespace='CELERY' means all celery-related configuration keys
#   should have a `CELERY_` prefix.
app.config_from_object("django.conf:settings", namespace="CELERY")
# Load task modules from all registered Django app configs.
app.autodiscover_tasks(lambda: settings.INSTALLED_APPS)


@setup_logging.connect
def _configure_celery_logging(**kwargs):
    """Preserve Django's container-separated LOGGING config inside Celery workers/beat."""
    if getattr(settings, "LOGGING", None):
        logging.config.dictConfig(settings.LOGGING)


@task_postrun.connect
def _close_db_connections_after_task(**kwargs):
    """Release stale/finished DB connections after every task across all pool types."""
    from django.db import close_old_connections, connection

    if not connection.in_atomic_block:
        close_old_connections()
