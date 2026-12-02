# Deployment and release controls

## Local and Windows deployment
Run as documented in README. Configure DB_PATH and APP_ENV as environment variables. For Windows PowerShell:
```powershell
$env:APP_ENV="development"
$env:DB_PATH="data/realstate.db"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Production readiness checklist — deliberately gated
This release is an executable first implementation, not a fully certified production system.
- Provision a fresh database, not the demo data. Set APP_ENV=production, ADMIN_EMAIL, ADMIN_PASSWORD (16+ characters), SECURE_COOKIES=1. Use a trusted HTTPS reverse proxy and restrict network access. Swagger is disabled in production. Provision unique credentials, role approval controls, MFA via an approved identity provider or gateway, and rate limiting at the reverse proxy.
- Add PostgreSQL/SQL Server migrations and load/concurrency testing before multiple worker instances or high-scale deployment. SQLite uses WAL and serializes writes; use one instance. Add monitoring, alerting, penetration testing, access reviews, encrypted disks/backups, secret rotation and data retention policy.
- Obtain local legal review of KRG provisions, amendment/renewal/termination workflows, taxes, agent authority, custody, and approved localized template text. Templates require documented legal approval; demo templates cannot activate production leases. Signed PDF/images can be uploaded and referenced; this is not an electronic-signature provider integration.
- Cash and bank transfers record externally confirmed receipts only. No cards, funds custody, live gateway, automatic bank reconciliation or automatic advance balances. Integrate approved local provider with signed callbacks, idempotency and reconciliation only after credentials/licensing. No automated enforcement of overdue payments.
- Monthly billing is persistent and idempotent with a periodic worker; run missed historical months via authorized billing screen. Confirm proration and any arrears practices with counsel and accepted contract terms. Fixed and monthly fee rules must be agreed before use. Owner statement is an operational statement, not audited general ledger or tax report.
- Renewal/termination requests, new agreement preparation and reviewed close-out are supported. Formal amendment versions, legally binding renewal and discrepancy resolution require counsel-approved extensions. Do not treat a date expiration as termination.
- Core interface navigation/controls support Sorani and Arabic with RTL, but remaining labels, reports, messages and validation strings require full professional translation. Printable HTML can be saved to PDF; CSV can open in Excel. No native server-generated PDF/XLSX yet.
- Private PDFs/JPEGs/PNGs are limited to 10 MB, access checked on download, stored in the DB, and downloaded as attachments. Add malware scanning, encryption at rest, content moderation and a dedicated private object store before real identity records are used. Public listings support HTTPS photograph URLs; use approved trusted image storage in production.
- In-app notifications work; outbound email/SMS/WhatsApp need credentialed providers and consent. The PWA caches only static shell assets, not private records.
- Complete live integration and acceptance tests using non-production data, covering organization-specific financial workflows. Do not call this system certified or legally compliant before approval.

## Backup and restore
Create a consistent snapshot while the app is running:
```bash
python scripts/backup.py data/realstate.db backups/realstate-2026-12-02.db
```
Copy encrypted backups to separately controlled storage. Validate restore on a staging server regularly. For restore: stop the service, back up the existing database and WAL/SHM files, restore into a **new** database path, confirm integrity, then switch DB_PATH and start. Never overwrite a live database.

## Operational settings
- APP_ENV=development or production
- DB_PATH=path to DB file
- ADMIN_EMAIL and ADMIN_PASSWORD: required for a fresh production database.
- SECURE_COOKIES=1: HTTPS-only session cookie; forced in production.
- PORT: set uvicorn port on command line; Docker uses port 8000.
