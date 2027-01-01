---
kind: reference
summary: How Attnd runs on Azure: the resources, start-up, settings and keys, files, email, releases and one-off commands.
read-when: changing anything about Azure hosting, its start-up, settings, files or email, or releasing to Azure
owns:
  - "scripts/azure/**"
  - "infra/**"
  - "attnd/azure.py"
  - "attnd/media.py"
  - "attnd/tests_azure.py"
  - "events/management/commands/start_event_ids.py"
  - ".gitattributes"
---
# Attnd on Azure

Heroku serves attnd.app and dev.attnd.app. Azure holds a second, separate copy of each on its own
`azurewebsites.net` address, until DNS moves. The same code runs on both; settings choose what it uses.

## Resources

One resource group each, `attnd-dev` and `attnd-prod`, in the "Claud Projects" subscription, region West Central US.

| Part | What it is |
|---|---|
| App Service | Linux, B1, Python 3.15, startup command `python scripts/azure/boot.py` |
| PostgreSQL | Flexible server 18, B1ms, 32 GB, 7 days of backups; the `pg_trgm` extension is allowed (`azure.extensions`) |
| Key Vault | `DATABASE_URL`, `SECRET_KEY`, `ACS_CONNECTION_STRING` and `ACS_EVENTS_KEY`, read by the site's own identity |
| Storage account | The private container `media`, opened by the site's own identity |
| Communication Services | Email, from an Azure address until `mg.attnd.app` is verified |

## Changing the setup

`infra/main.bicep` describes all of it, once for both environments; `infra/dev.bicepparam` and `infra/prod.bicepparam`
hold what differs, app settings included. A lasting change goes into these files first, then to Azure. An urgent change
made directly goes into the files afterwards.

1. `bicep build infra/main.bicep --outfile infra/main.json`, commit both and push: Azure reads the compiled file by
   link, `https://raw.githubusercontent.com/apbeers/Attnd-Web/<commit>/infra/main.json`, always of an exact commit.
2. Preview: POST `{"properties": {"mode": "Incremental", "templateLink": {"uri": <link>}, "parameters": {…}}}` to
   `.../resourceGroups/attnd-dev/providers/Microsoft.Resources/deployments/main/whatIf` and read what would change. The
   parameters are those of `bicep build-params infra/dev.bicepparam --stdout` (`parametersJson`).
3. Deploy: PUT the same body to `.../deployments/main`. Changed app settings restart the site.

Incremental deployments never delete: remove a resource you took out of the file by hand. **App settings are the exception**: the file's list
replaces them all. Secrets are never in the files: without `dbPassword` and `secretKey` a deployment leaves the
database's password and the vault alone. Give both only for a new environment, with `mailEvents=false` until its site runs.

## Names and certificates

`infra/names.bicep` puts host names on a web app with App Service's free certificates, which renew by themselves as long
as the DNS record points at the app and `/.well-known/acme-challenge/` and `/.well-known/pki-validation/` stay reachable.
For a new name, in this order (parameters `name`, `suffix`, `names`):

1. Deploy `names.json` with `add=true`. The `asuid` TXT record in `infra/dns.bicep` proves the name is ours, so this
   works before the record moves. Never for a name already in use: it takes the certificate off.
2. Change the record in `infra/dns.bicep` and deploy `dns.json` to `attnd-prod`.
3. Deploy `names.json` again without `add`: makes the certificates and turns HTTPS on. Until then browsers warn.

`SITE_URL` in the environment's `.bicepparam` decides the site's own name; `ALLOWED_HOSTS_EXTRA` keeps the
`azurewebsites.net` name working, which the email delivery reports use.

## Moving DNS

`infra/dns.bicep` (group `attnd-prod`) holds the zones of `attnd.app` and `attnd.site`. They start as a copy of what
Namecheap serves, still pointing at Heroku, so that changing the nameservers and moving the site are two separate steps:

1. Compare the zones with Namecheap's Advanced DNS page: records nobody can list from outside show only there
   (done 2027-01-01).
2. Turn DNSSEC off for `attnd.app` at Namecheap (done 2027-01-01) and wait a day. Skipping the wait makes the domain
   unreachable. Namecheap drops the signatures at once, so until resolvers forget the old key some lookups fail
   (`https://dns.google/resolve?name=attnd.app&type=A` answers status 2).
3. Enter Azure's nameservers at Namecheap for both domains. Visitors still reach Heroku.
4. Point one name at a time at Azure (`dev` first): change the record, add the name to the web app with a certificate,
   set `SITE_URL`, run the live tests. Going back is changing the record back (TTL 5 minutes).
5. On production: remove `EMAIL_ALLOWED_RECIPIENTS`, `STAFF_ALERTS_OFF` and the Stripe names in `LEAVE_OFF`, stop
   Heroku's scheduler and worker at the same moment, and send Stripe's webhook to the new site.

Namecheap's mail forwarding for `attnd.site` ends with step 3.

## Start-up

`scripts/azure/boot.py` does the work of Heroku's release phase, web dyno, `tasks` dyno and Scheduler in one container:
settings, the Procfile's release steps, then gunicorn, `run_tasks` and `run_scheduled_tasks` every 10 minutes
(`SCHEDULER=0` leaves the last one out). If `migrate` or another needed step fails, the site doesn't start and App
Service keeps the version before. Every process gets a `DYNO` name and the commit as `HEROKU_SLUG_COMMIT`, because the
logs, the job records and the covers read those names. The commit comes from `scripts/azure/COMMIT`, which GitHub fills in when it
makes the zip (`.gitattributes`).

**Connections:** B1ms leaves about 35. One copy may hold 16 (`DB_POOL_MAX=10`, and 3 for each `manage.py` process), and
two copies overlap during a restart.

## Settings and keys

App Service settings win over `/home/attnd/env.json`, which holds the keys that were copied from Heroku. To send that
file again: set `INTAKE_SHA256` to the SHA-256 of a new random token. The container then serves only a POST to
`/intake` with that token, stores what it gets, and starts. A one-off Heroku dyno sends the values, so they pass through
no chat and no repository. `LEAVE_OFF` names stored keys to leave blank (`STRIPE_SECRET_KEY,…`).
Don't use an empty App Service setting for that: Azure may drop it, and then the stored key counts.

`RUN_ONCE` is one `manage.py` command that runs one time for each new value, after the start. Its output is in the
container log.

`FIRST_EVENT_ID` (`manage.py start_event_ids`) numbers events of a new database from there: phones remember an event by
its number, and an old number must not open somebody else's event.

**While Heroku still serves the site**, the copy on Azure keeps quiet: `STAFF_ALERTS_OFF=all`,
`EMAIL_ALLOWED_RECIPIENTS` set, and `LEAVE_OFF` with `INDEXNOW_KEY` and, on production, `STRIPE_SECRET_KEY` and
`STRIPE_WEBHOOK_SECRET`. Its database has no phones, so it sends no pushes. Search engines get `noindex` while `SITE_URL` is an
`azurewebsites.net` address (`environment.on_host_address`).

## Files and images

With `AZURE_STORAGE_ACCOUNT` set, `attnd/azure.py` `BlobStorage` is the default storage, and `attnd/media.py` serves the
files at `/media/`. Resized images have a signed address and are made when they are first opened. Files come with a
sandbox policy, because people upload them and they are on our own domain.

## Email

With `ACS_CONNECTION_STRING` set, `console.mail.AzureEmailBackend` sends through Communication Services. Event Grid posts the delivery
reports to `/email/azure/<ACS_EVENTS_KEY>/`, which moves the rows of the Emails log on. Limits of a new
account: 30 a minute and 100 an hour.

## Release

The Azure connector's `release` takes GitHub's zip link of a commit. App Service installs from `uv.lock` and runs
`bin/post_compile` (`POST_BUILD_COMMAND`). "Succeeded" means only that the files arrived: check the commit in the
container log and `/health/`. Don't change settings while a release runs.
