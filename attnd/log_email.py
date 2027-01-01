"""The email to ADMINS when the database is down, at most one an hour.

Every other error is an error group and reaches staff as an alert (diagnostics/errors.py), which needs the database.
Until 2027-01-01 Django emailed each failed request here, and used up the subscription's email limit.
"""
import tempfile
import time
from pathlib import Path

from django.db import InterfaceError, OperationalError
from django.utils import log

GAP = 3600


def marker():
    return Path(tempfile.gettempdir()) / 'attnd-admin-email'


def first_this_hour():
    """Every process of the container shares the file."""
    try:
        if time.time() - marker().stat().st_mtime < GAP:
            return False
    except FileNotFoundError:  # Not logged: no email yet
        pass
    marker().touch()
    return True


class AdminEmailHandler(log.AdminEmailHandler):
    def emit(self, record):
        from console.mail import quiet
        try:
            error = record.exc_info[1] if record.exc_info else None
            if isinstance(error, (OperationalError, InterfaceError)) and not quiet() and first_this_hour():
                super().emit(record)
        except Exception:
            self.handleError(record)  # Not logged: this is the log handler; handleError prints it to stderr
