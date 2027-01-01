"""Emails errors to ADMINS like Django does, without letting a refused email turn into a second error."""
from django.utils import log


class AdminEmailHandler(log.AdminEmailHandler):
    def emit(self, record):
        try:
            super().emit(record)
        except Exception:
            self.handleError(record)  # Not logged: this is the log handler; handleError prints it to stderr
