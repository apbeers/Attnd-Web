---
kind: reference
summary: Platform → Books, the business's bookkeeping for Schedule C: the Stripe sync, expenses and receipts, owner entries, bank statements, the report and its exports.
read-when: changing the books, the Stripe sync, expense categories, bank statement imports or the Schedule C report
owns:
  - "platform_admin/books*.py"
  - "platform_admin/views_books.py"
  - "platform_admin/forms_books.py"
  - "platform_admin/urls_books.py"
  - "platform_admin/tests_books.py"
  - "platform_admin/templates/platform_admin/books*.html"
  - "platform_admin/management/commands/sync_stripe_books.py"
  - "console/components/catalog_books.py"
---
# Bookkeeping for Schedule C (Platform → Books)

Attnd, LLC is a single-member LLC, so its profit goes on the owner's Schedule C (Form 1040). **Platform → Books**
(`/console/platform/books/`, the `books` namespace) keeps the books through the year, so the report for any date
range is ready at any time, the year end included. Every page and answer says it is a bookkeeping aid, not tax advice
(`books.DISCLAIMER`).

## Who can use it

`platform_admin.manage_books` (declared on `StripeTransaction`): the Platform admins role and superusers. Every view
is `@requires` it (404 for anyone else) and every row is read through `Model.objects.for_user(user)`
(`BooksQuerySet`: all rows for someone with the permission, none otherwise). The Platform nav shows **Books** for them
(`areas.AREAS`).

## Components

The pages are drawn by components (`console/components/catalog_books.py`, the same permission, superuser audience),
so each also works as an Ask Attnd chat card and an MCP card with working buttons: `books_report` (the Schedule C
lines and net profit for a period, YTD by default; its `notices` part heads every tab), `expense_row` (expand: this
year's, drafts first) and `expense_form` (add / edit, Delete), `owner_entry_row` and `owner_entry_form`,
`statement_line_row` (expand: the open lines; Link / Make a draft / Ignore = `resolve_statement_line`),
`bank_statements` (the upload form, banks and uploads) and `books_stripe` (Sync now, Read all again). Deletes ask on
the page (`confirm_text`); everything else is a plain form that History or Delete takes back. The CSV downloads are
`BESPOKE` links (`books_report` offers them in the chat).

## Income from Stripe (`books_stripe.py`)

- **What is read**: `GET /v1/balance_transactions` only (read-only on Stripe), with the key Billing uses
  (`STRIPE_SECRET_KEY`). The first run reads everything, later runs from a day before the newest stored row (**Read all again**,
  `from_start`, reads everything, e.g. after the key gains a permission); at most
  5,000 rows a run. Each is stored once by its id (`StripeTransaction.stripe_id`, unique; `update_or_create` under a
  row lock), so running it twice, or two runs at once, never doubles a row; a row Stripe changed is updated.
- **When**: the scheduler's `books` step (every 6 hours, `books.scheduled`; it also deletes receipts no expense has
  used for 2 days), **Sync now** on the Stripe tab (`sync_stripe_books`), and `manage.py sync_stripe_books` (prints
  the key's mode, never the key). Each run is a `StripeSync` row and logs `server.books.stripe_sync`.
- **Kinds** (`classify`: Stripe's `reporting_category`, then its `type`): charge, refund (refunds and refund
  failures), dispute (disputes, their reversals and dispute adjustments), fee (Stripe's own fee transactions), payout
  (payouts, their failures and reversals), other (anything else, e.g. a top-up: stored and shown with a warning, never
  counted).
- **Sales tax**: Stripe Managed Payments is the merchant of record: it collects the sales tax with the charge,
  withholds it and files it. Stripe reports that tax inside the transaction's fee (`fee_details` entries whose type
  names tax). The sync takes it out: `tax_usd` = that tax, `fee_usd` = Stripe's own fees. When Stripe gives no tax
  line for a charge, the tax our invoice recorded for that charge (`Invoice.tax_usd`, from Checkout's
  `total_details`) is used.
- **Missing permission**: the production key is restricted. A `PermissionError` / 403 ends the run as
  `permission`, logs `server.books.stripe_permission` and the Books page shows which permissions to add
  (`PERMISSIONS`: Balance Read is the one the sync needs; Payouts, Disputes, Charges and Refunds Read for the links).
  The open owner task is in `SETUP.md`.

## Expenses, receipts and owner entries

- **Expense** (`add_expense`, `edit_expense`, `delete_expense`): date, payee, amount, the Schedule C category (below),
  a description (required for Part V other expenses), note, a receipt and **paid from** (the business account, or the
  owner's personal card: then it also counts as an owner contribution). No category = a **draft** (made from a bank
  statement): left out of the totals until the owner categorises it.
- **Receipts** (an image or PDF, ≤ 10 MB, the type sniffed from the bytes) are stored in the database (`Receipt`,
  like chat attachments), never at a public address: `books:receipt` serves one only to people with the permission
  (`Cache-Control: private, no-store`). A receipt stays when its expense is deleted or it is replaced, so Undo can
  bring the expense back with it; the scheduler deletes receipts no expense has used for 2 days.
- **Owner entries** (`add_owner_entry`, `edit_owner_entry`, `delete_owner_entry`): draws (money to the owner) and
  contributions (money in from the owner), never on Schedule C. A draft (from a bank statement) becomes a real entry
  when saved.
- **Undo and History**: `Expense` and `OwnerEntry` are tracked by Undo (`console/undo.py` `TRACKED`), so every add,
  edit and delete is one Undo step and a History entry; only someone with `manage_books` can undo them. Their deletes
  therefore ask only on the page (`ask='page'`). The Stripe sync, a statement upload and a statement line decision
  are History entries (`credit.history`).

## Schedule C lines (`books.CATEGORIES`)

| Line | Category | Notes |
|---|---|---|
| 1 | Gross receipts | Stripe charges less the sales tax collected |
| 2 | Returns and allowances | refunds and disputes lost (less the tax that went back), less disputes won |
| 3–7 | | 3 = 1 − 2; 4 cost of goods sold and 6 other income are 0; 7 = gross income |
| 8 | Advertising | |
| 9 | Car and truck expenses | entered by hand (the mileage rate × miles, or actual costs) |
| 10 | Commissions and fees | Stripe's fees (from the sync) plus fees entered by hand |
| 11–23 | Contract labor, depletion, depreciation, employee benefits, insurance, interest (16a mortgage, 16b other), legal and professional, office, pension, rent (20a vehicles and equipment, 20b property), repairs, supplies, taxes and licenses | one category each |
| 24a / 24b | Travel / meals | meals count 50% |
| 25, 26 | Utilities, wages | |
| 27a | Energy efficient commercial buildings deduction | |
| 27b | Other expenses (Part V) | each with a description; Part V lists them by description |
| 28, 29 | Total expenses (8–27), tentative profit | |
| 30 | Business use of your home | entered by hand once a year; not in line 28 |
| 31 | Net profit | 29 − 30 |

Kept apart, never on the totals: owner draws and contributions (contributions include expenses paid personally), the
sales tax collected, Stripe payouts (transfers to the bank, for reconciliation) and Stripe rows of kind other.

## Bank statements (`books_statements.py`)

`upload_bank_statement` takes a CSV and a bank name. Its column mapping (date, description, and either one signed
amount column or money-out and money-in columns, plus "money out is positive") is saved per bank (`BankMapping`): empty
columns use the saved mapping, or the first time a guess from the header names. Dates are read month first (US banks).
Each line is imported once (`StatementLine.fingerprint`: bank, date, amount, description and its occurrence in the
file, so a re-upload or overlapping statements skip what is there, while two identical lines on one day stay two),
then:

1. money in that is a Stripe payout (a payout of that amount up to 5 days before, or a line naming Stripe) is marked
   a payout: never income again (the income is the Stripe charges);
2. a line with a possible match (an expense or owner entry of the same amount within 3 days, not linked to another
   line) waits under **To decide** with its suggestions;
3. anything else becomes a draft: money out a draft expense, money in a draft owner contribution.

`resolve_statement_line` links a waiting line to an expense or owner entry (same amount, not linked elsewhere), makes
a draft from it or ignores it. A line whose draft or match was deleted since is back under To decide. The import logs
`server.books.statement_imported` (counts only).

## The report and the exports (`books.py`)

`books.period` reads `?period=ytd` (the default) | `month&month=YYYY-MM` | `quarter&year=&quarter=` | `year&year=` |
`custom&start=&end=` (both ends inclusive). Dates are in Texas time (`BOOKS_TZ`, America/Chicago): a Stripe charge at
11 pm on Dec 31 in Austin is in that year. `books.report` gives lines 1–31, Part V, the owner's draws and
contributions, the sales tax, Stripe's payouts and what waits (drafts, statement lines, the last sync), plus a rough
self-employment tax estimate (15.3% of 92.35% of a positive net profit, a quarter of it for a full year; labelled an
estimate, not advice).

- **The page** (`books:home`, read `books`): tabs Schedule C, Expenses, Owner, Stripe, Bank statements; a period
  picker; warnings for drafts, lines to decide and a failed sync.
- **CSV** (reads with `data='csv'`, so Ask Attnd and MCP get rows): `books_transactions_export`
  (`transactions.csv`: every Stripe row, expense and owner entry with its line, amount, sales tax and what it counts
  for) and `books_summary_export` (`schedule-c.csv`: the lines, Part V and what is kept apart). Text goes through
  `csv_safe`. Exports are reads (the person's own download), so they never ask, like the other CSV exports.
- **As data**: the function read `books_report` (`platform_admin/reads.py`, area `books`) returns the same report
  (amounts as strings with cents), so "what's my profit so far this year" is answered in the chat and over MCP.

## Ask Attnd and MCP

Every action and read is declared once (`@agent_action` in `views_books.py`, `@capability` for `books_report`), with
an `example`, so the console, the chat and MCP run the same views. They are catalog, not core: the chat sends them
deferred behind tool search and MCP reaches them through the gateway or by name. None always asks: everything stays
inside Attnd and Undo takes the changes back, and the sync only reads Stripe.

Tests: `platform_admin/tests_books.py`.
