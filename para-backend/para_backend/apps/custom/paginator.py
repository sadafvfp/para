from django.core.paginator import Paginator
from django.db import connection, transaction, OperationalError
from django.utils.functional import cached_property


class TimeLimitedPaginator(Paginator):
    """
    Paginator that enforces a timeout on the count operation.
    If the operations times out, a fake bogus value is returned instead.
    """

    @cached_property
    def count(self):
        # Wrap atomic() inside try/except so a PostgreSQL statement_timeout rolls
        # back cleanly instead of leaving an aborted transaction/savepoint.
        try:
            with transaction.atomic(), connection.cursor() as cursor:
                if connection.vendor != "sqlite":  # pragma: no cover
                    cursor.execute("SET LOCAL statement_timeout TO 200;")
                return super().count
        except OperationalError:
            return 9999999999
