---
kind: reference
summary: Heroku Procfile and release phase; see ci-pipelines.md for CI.
read-when: changing deployment, the release phase or Heroku setup
owns:
  - "Procfile"
  - ".github/workflows/web.yml"
---
# Deployment

## Deployment

CI/CD for all three repos (develop → dev, main → production) is documented in `SETUP.md`.

**Release gate (off by default).** With the repository variable `JOURNEY_GATE` = `true`, web.yml's
`journey-gate` job makes the production deploy wait for a passing customer journey (commit status `journey` on the
commit being deployed or the develop commit it merges; `scripts/ci/journey_gate.sh`). Unset, the job is skipped and
the deploy goes ahead as before. Run **Customer journey** on develop before merging to main when it is on
([`journey.md`](journey.md) → The release gate).

Heroku `Procfile`:
```
release: python manage.py migrate --noinput && python manage.py createcachetable && python manage.py collectstatic --noinput && python manage.py seed_test_data && python manage.py load_showcase_events --if-enabled && python manage.py publish_snapshots && (python manage.py store_graph || true)
web: gunicorn attnd.asgi --worker-class asgi --workers 1 --timeout 300
worker: python manage.py process_ingest_jobs   # optional, scaled to 0 by default
```
`seed_test_data` keeps the App Review sample events FWFM2026 / ATIS2026 / DACN2026 current (start times rolled forward
on every deploy). They stay on production on purpose: App Review uses them.
`store_graph` keeps the platform graph this release ships as a snapshot (the Changes view, the diff overlay, the
deprecation link; [`platform-graph.md`](platform-graph.md) → Releases). It never fails a release: no graph, an
unreadable one or any error is reported and it exits 0 (and `|| true` besides).
