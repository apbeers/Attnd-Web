"""What the AI import asks of the features above it (attnd/hooks.py): Prospects and Studio plug in from their
AppConfig.ready, so `scrape` never imports them.

Providers:
- `test_import_dates(job, event, data)`: after a prospect's import (trigger `prospect`), the prospect's next dates win over
  the edition the website showed; returns the note for the result ('' = nothing to say)
  (prospects.testing.align_job_dates).

Signals (sender=IngestJob):
- `job_restarted(job, again)`: `jobs.restart` replaced a job with a copy; the prospect it was importing follows the
  new one (prospects.testing.follow_restart).
- `studio_import_requested(job, event)`: a create import that ticked "Bring the website into Studio" made its event
  (not a test import, a job with a website and a person); Studio checks the person is staff and starts the site
  import (studio.importer.bring_in_import).
- `test_import_done(job)`: a testing-only import is done; Prospects links the event and moves the prospect on
  (prospects.testing.job_finished). An error is logged by scrape and never fails the job.
"""

from django.dispatch import Signal

from attnd.hooks import Provider

test_import_dates = Provider('scrape.hooks.test_import_dates')

job_restarted = Signal()
studio_import_requested = Signal()
test_import_done = Signal()
