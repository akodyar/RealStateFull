# RealStateFull
**Rental and property management for the Kurdistan Region of Iraq.** A working, original rental-only application with server-side persistence, four role-specific workspaces and independent brokerage / management assignments.

> Development release, not a certified production payment or legal platform. Read [legal review](docs/LEGAL.md) and [production checklist](docs/DEPLOYMENT.md) before deploying real customer data. Demo accounts and templates are never seeded in production.

## Run locally (Windows, macOS or Linux)

### Recommended: Docker Compose
Install Docker with Compose support. Copy `.env.example` to `.env` and set a strong, unique `POSTGRES_PASSWORD` in that file. Then run:

```bash
docker compose up --build
```

Open **http://localhost:8000**. The React interface is in Kurdish Sorani (کوردیی سۆرانی), with right-to-left layout. PostgreSQL starts as a separate service, stores data in a persistent named volume, and initializes the schema on first run. Development API documentation: http://localhost:8000/docs.

### Without Docker
Install PostgreSQL 16+, Python 3.12+ and Node.js 22+. Create a new PostgreSQL database and a dedicated user with permission to create its tables. Configure `DATABASE_URL` or the standard `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` variables in your shell. The application does not automatically load `.env` outside Compose.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
cd frontend
npm ci
npm run build
cd ..
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The compiled React bundle is included, so the Node build is only necessary when changing the frontend or rebuilding from source.

### Demo users
On a fresh development database, the application generates a unique demo password and prints it once in your local startup terminal. Use that password for the demo accounts below. Alternatively, set your own strong `DEMO_PASSWORD` environment variable before the first run. No shared password is included in the repository.

| Role | Email |
|---|---|
| Owner | owner@demo.test |
| Renter | renter@demo.test |
| Agent / broker | agent@demo.test |
| System Agent / manager | system@demo.test |
| Administrator | admin@demo.test |
| Independent renter for testing | renter2@demo.test |

The sample listing "شوقەی دیدەنی پارک" (Park View Apartment) uses different broker and manager accounts. The renter demo has one active development lease. Other listings are available for applications. Demo payment evidence does not transfer actual funds.

### Explore a complete workflow
1. Sign in as renter2, apply for شوقەی دیدەنی پارک (Park View Apartment).
2. Sign in as agent, approve application and create contract for the applicant using demo template; enter the rent and security deposit.
3. Owner and renter each approve; authorized broker records signed-copy reference. Admin records legal review.
4. Renter and owner submit required deposit and brokerage payment evidence, and authorized recipients or admin verify externally received funds.
5. Agent activates lease. Listing is withdrawn, invoices generated and property appears in the renter's current rentals.
6. Renter submits rent/service payment claims (partial, individual or combined same-currency); assigned manager verifies permitted collections. Management commission is based only on rent collected when configured.
7. Renter submits maintenance request; manager provides estimate; owner approves; manager completes work and provides receipt.
8. For close-out, admin records legal approval, final bills, inspection and documented deposit settlement. No automatic eviction or disconnection.

## Main capabilities
- Public searchable marketplace, favourites, viewing and application requests, multi-unit property records.
- Property ownership verification; agent assignment proposals, acceptance, dates, authority, scoped fees and reassignment history.
- Contract version snapshot, party approvals, signature and legal formalities, deposit/fee activation gates; printable multilingual template content.
- Automatic idempotent recurring rent and fixed-utility invoices; meter, variable/shared, one-time service charges with evidence. Server-side exact-money calculations.
- Cash/transfer claims, pending verification, same-currency combined allocations, partial payments, unique references, receipts.
- Separate deposit liability, commission, management fee, rent and service ledger entries, documented deposit refunds/deductions; owner income statements and external settlement records.
- Maintenance estimates, approval, schedule, work orders, expense responsibility and status.
- Role and property-scoped dashboards, reports, CSV export compatible with Excel, printable contracts/receipts, in-app notices, audit log, private evidence uploads.
- Responsive layout, Kurdish Sorani interface, forms, notifications, validation messages and printable reports with right-to-left layout; installable PWA shell on supported browsers.
- OpenAPI in development, Docker Compose, schema initialization and upgrade-safe additive tables, backup script.

## Architecture and business documentation
- [Software requirements, permission matrix, process and ER diagram](docs/SRS.md)
- [KRG legal research and approval checklist](docs/LEGAL.md)
- [Deployment, security, backup and limitations](docs/DEPLOYMENT.md)
- Backend: FastAPI + PostgreSQL, scrypt password hashes, opaque cookie sessions, CSRF protection, parameterized SQL, scoped authorization, atomic transactions.
- Frontend: React components, responsive CSS, Sorani localization and real API calls. Source: `frontend/src/`; production build: `app/static/app.js`.
- PostgreSQL persists relational data and private documents. All credentials, legacy database files and backups must remain private and outside Git.

## Tests
Set `TEST_DATABASE_URL` to a disposable PostgreSQL database whose user can create and drop schemas, then run:
```bash
python -m pip install httpx
python -m unittest discover -s tests -v
```
The tests isolate data in a temporary schema and cover authorization, contract approval, activation gates, recurring invoices, partial collections, fee calculation, balanced ledger, reassignment, maintenance and deposit close-out. An optional offline test mode uses an installed `@electric-sql/pglite` package: set `PGLITE_MODULE` to the absolute path of its ESM entry. This exercises PostgreSQL SQL semantics, but does not replace testing the production psycopg connection against a PostgreSQL server.

## Existing SQLite data
If you have data from the former version, stop both app versions and preserve a backup. Create a new, empty PostgreSQL database, configure the connection, and before starting the new app run:
```bash
python scripts/migrate_sqlite.py /path/to/old/realstate.db
```
The importer preserves IDs and checks row counts. It does not overwrite existing target data, and deliberately excludes old sessions. Review migrated data and financial totals in staging before use. No real customer database was migrated in this release.
