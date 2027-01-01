---
kind: reference
summary: How Attnd runs on Azure: the resources, start-up, settings and keys, files, email, releases and one-off commands.
read-when: changing anything about Azure hosting, its start-up, settings, files or email, or releasing to Azure
owns:
  - "scripts/azure/**"
  - "infra/**"
  - "attnd/azure.py"
  - "attnd/forward.py"
  - "attnd/media.py"
  - "attnd/tests_azure.py"
  - "events/management/commands/start_event_ids.py"
  - ".gitattributes"
---
# Attnd on Azure

Azure serves attnd.app, attnd.site, dev.attnd.app and dev.attnd.site since 2027-01-01. The old copies on Heroku still run on
their `herokuapp.com` names with their own databases, until the owner has them deleted. The same code runs on both;
settings choose what it uses.

## Resources

One resource group each, `attnd-dev` and `attnd-prod`, in the "Claud Projects" subscription, region West Central US.

| Part | What it is |
|---|---|
| App Service | Linux, B1, Python 3.15, startup command `python scripts/azure/boot.py` |
| PostgreSQL | Flexible server 18, B1ms, 32 GB, 7 days of backups; the `pg_trgm` extension is allowed (`azure.extensions`) |
| Key Vault | `DATABASE_URL`, `SECRET_KEY`, `ACS_CONNECTION_STRING` and `ACS_EVENTS_KEY`, read by the site's own identity |
| Storage account | The private container `media`, opened by the site's own identity |
| Communication Services | Email: production from `mg.attnd.app`, dev from an address of Azure's own |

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
`azurewebsites.net` name working, which Azure's health check and the email delivery reports use. Page visits there are
forwarded to `SITE_URL` (`attnd/middleware.py`), since forms sent from that name are refused.

## DNS

`infra/dns.bicep` (group `attnd-prod`) holds the zones of `attnd.app` and `attnd.site`; Namecheap only holds the
registration and Azure's nameservers. Change the file, then deploy `infra/dns.json` to `.../deployments/dns`: a record
changed elsewhere is overwritten. Names have a TTL of 5 minutes.

**Going back to Heroku**, while its apps exist: put the `herokudns.com` targets and addresses from before commit
`c912c0c` back into the file (`git show 8ff76ec:infra/dns.bicep`) and deploy it.

### The old Heroku copies

For a day or two after a nameserver change, some resolvers still give Heroku's address (on 2027-01-01 Claude's MCP
sign-in reached Azure and its next call the old copy, which refused the token). `FORWARD_TO` on a Heroku app
(`attnd-prod-vggsor.azurewebsites.net` or `attnd-dev-7bzbs4.azurewebsites.net`) makes it pass every request on to Azure
(`attnd/forward.py`) instead of serving its own copy; remove the variable to undo it. Check a request's real
destination in Heroku's router log: a client can't tell the two apart. Turn Heroku's dynos off once that log is quiet.

DNSSEC is off for both domains. Before changing nameservers again, keep it off for a day first: resolvers that still
hold an old key can't reach the domain at all.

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

**A second copy of a live site** has to keep quiet: `STAFF_ALERTS_OFF=all`, `EMAIL_ALLOWED_RECIPIENTS` set, and
`LEAVE_OFF` with `INDEXNOW_KEY`, `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET`. Search engines get `noindex` while
`SITE_URL` is an `azurewebsites.net` address (`environment.on_host_address`).

## Files and images

With `AZURE_STORAGE_ACCOUNT` set, `attnd/azure.py` `BlobStorage` is the default storage, and `attnd/media.py` serves the
files at `/media/`. Resized images have a signed address and are made when they are first opened. Files come with a
sandbox policy, because people upload them and they are on our own domain.

## Email

Production sends as `DoNotReply@mg.attnd.app`. An own domain (`mailDomain`) is verified once its records are public: POST
`{"verificationType": "Domain"}` (then `SPF`, `DKIM`, `DKIM2`) to `.../domains/<domain>/initiateVerification`. Only then
may `mailDomainReady` be true, which links it and makes it the sender.

With `ACS_CONNECTION_STRING` set, `console.mail.AzureEmailBackend` sends through Communication Services. Event Grid posts the delivery
reports to `/email/azure/<ACS_EVENTS_KEY>/`, which moves the rows of the Emails log on. Limits of a new
account: 30 a minute and 100 an hour, but far less got through on 2027-01-01, and every project in the subscription
shares them ([emails.md](../web/emails.md) → Sending limits).

## Release

The Azure connector's `release` takes GitHub's zip link of a commit. App Service installs from `uv.lock` and runs
`bin/post_compile` (`POST_BUILD_COMMAND`). "Succeeded" means only that the files arrived: check the commit in the
container log and `/health/`. Don't change settings while a release runs.
