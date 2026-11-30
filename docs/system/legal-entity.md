---
kind: reference
summary: Attnd is a service of Attnd, LLC: where that must appear.
read-when: adding a customer-facing surface (page, email, invoice, store text)
owns:
  - "templates/legal/**"
  - "attnd/tests_legal.py"
---
# The legal entity

## The legal entity 

Attnd is a service of **Attnd, LLC** (`settings.LEGAL_NAME`, env `LEGAL_NAME`; `LEGAL_ADDRESS` its mailing address,
`LEGAL_EMAIL` the contact, default support@attnd.app). Everything a customer sees names the LLC, never a person: the
legal line `templates/legal/_line.html` (context processor `console.context_processors.legal`) on the home page, the
console (under every page; not the full-screen chat), sign-in, sign-up (accounts are with the LLC), join pages; the
privacy policy ("Attnd is provided by Attnd, LLC"); every email's footer; invoices and receipts (the seller); hosted
Studio sites ("Made with Attnd, a service of Attnd, LLC. Content by the event organizer"). Stripe is the LLC's
account. New customer-facing surfaces use the same line. Tests: `attnd/tests_legal.py`.
