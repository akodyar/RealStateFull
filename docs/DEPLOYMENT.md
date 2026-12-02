# Deployment and release controls

## Local and Windows deployment
Run as documented in README. For Docker Compose, copy `.env.example` to `.env` and fill the new unique PostgreSQL password. For a native Windows installation, set the following connection variables in PowerShell using your actual PostgreSQL settings:
```powershell
$env:APP_ENV="development"
$env:PGHOST="localhost"
$env:PGPORT="5432"
$env:PGDATABASE="realstate"
$env:PGUSER="realstate"
# Set PGPASSWORD securely for this session, or use a PostgreSQL password file.
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Production readiness checklist — deliberately gated
This release is an executable first implementation, not a fully certified production system.
- Provision a fresh database, not the demo data. Set APP_ENV=production, ADMIN_EMAIL, ADMIN_PASSWORD (16+ characters), SECURE_COOKIES=1. Use a trusted HTTPS reverse proxy and restrict network access. Swagger is disabled in production. Provision unique credentials, role approval controls, MFA via an approved identity provider or gateway, and rate limiting at the reverse proxy.
- PostgreSQL identity columns, foreign keys and transaction-scoped advisory locking protect write workflows. Use one application instance until multi-worker and high-scale load/concurrency testing is complete. Add versioned, reviewed schema migrations for future releases. Add monitoring, alerting, penetration testing, access reviews, encrypted disks/backups, secret rotation and data retention policy.
- Obtain local legal review of KRG provisions, amendment/renewal/termination workflows, taxes, agent authority, custody, and approved localized template text. Templates require documented legal approval; demo templates cannot activate production leases. Signed PDF/images can be uploaded and referenced; this is not an electronic-signature provider integration.
- Cash and bank transfers record externally confirmed receipts only. No cards, funds custody, live gateway, automatic bank reconciliation or automatic advance balances. Integrate approved local provider with signed callbacks, idempotency and reconciliation only after credentials/licensing. No automated enforcement of overdue payments.
- Monthly billing is persistent and idempotent with a periodic worker; run missed historical months via authorized billing screen. Confirm proration and any arrears practices with counsel and accepted contract terms. Fixed and monthly fee rules must be agreed before use. Owner statement is an operational statement, not audited general ledger or tax report.
- Renewal/termination requests, new agreement preparation and reviewed close-out are supported. Formal amendment versions, legally binding renewal and discrepancy resolution require counsel-approved extensions. Do not treat a date expiration as termination.
- The React interface uses Sorani and RTL, including user-facing messages, printed receipts and CSV headers. Have a native Sorani speaker review terminology and counsel review all legal translations before production. User-provided and previously stored text is not automatically translated. Printable HTML can be saved to PDF; CSV can open in Excel. No native server-generated PDF/XLSX yet.
- Private PDFs/JPEGs/PNGs are limited to 10 MB, access checked on download, stored in the DB, and downloaded as attachments. Add malware scanning, encryption at rest, content moderation and a dedicated private object store before real identity records are used. Public listings support HTTPS photograph URLs; use approved trusted image storage in production.
- In-app notifications work; outbound email/SMS/WhatsApp need credentialed providers and consent. The PWA caches only static shell assets, not private records.
- Complete live integration and acceptance tests using non-production data, covering organization-specific financial workflows. Do not call this system certified or legally compliant before approval.

## Backup and restore
Use PostgreSQL client tools matching the server major version. With the PostgreSQL connection variables configured, create a consistent, custom-format backup:
```bash
python scripts/backup.py backups/realstate.dump
```
For Compose, create a dump inside the database container and copy it out (works with PowerShell without binary stream redirection):
```bash
docker compose exec postgres pg_dump -U realstate -d realstate -Fc -f /tmp/realstate.dump
docker compose cp postgres:/tmp/realstate.dump backups/realstate.dump
```
Create the local backups directory first and substitute your database/user names if different. Copy encrypted backups to separate controlled storage. Validate restoration into a **new, empty** PostgreSQL database using `pg_restore`; check integrity, row counts, access scope and financial reconciliation before switching connection settings. Never overwrite a live database. Keep the original SQLite backup if migrating legacy data.

## Operational settings
- `APP_ENV`: development or production.
- `DATABASE_URL`: PostgreSQL connection string, or `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` and optional `PGSSLMODE`.
- `ADMIN_EMAIL` and `ADMIN_PASSWORD`: required for a fresh production database.
- `SECURE_COOKIES=1`: HTTPS-only session cookie; forced in production.
- `DEMO_PASSWORD`: optional unique local development password.
- Port: set the uvicorn port on the command line; Compose maps container port 8000 to localhost.
