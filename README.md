# RealStateFull
**Rental and property management for the Kurdistan Region of Iraq.** A working, original rental-only application with server-side persistence, four role-specific workspaces and independent brokerage / management assignments.

> Development release, not a certified production payment or legal platform. Read [legal review](docs/LEGAL.md) and [production checklist](docs/DEPLOYMENT.md) before deploying real customer data. Demo accounts and templates are never seeded in production.

## Run locally (Windows, macOS or Linux)
Python 3.12+ recommended. No separate frontend build or database installation is required for evaluation.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open **http://localhost:8000**. The SQLite database and sample dataset are created on first run. Interactive development API documentation: http://localhost:8000/docs.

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

The sample listing "Park View Apartment" uses different broker and manager accounts. The renter demo has one active development lease. Other listings are available for applications. Demo payment evidence does not transfer actual funds.

### Explore a complete workflow
1. Sign in as renter2, apply for Park View Apartment.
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
- Responsive layout, Kurdish Sorani/Arabic navigation and key controls with right-to-left orientation; installable PWA shell on supported browsers.
- OpenAPI in development, Docker Compose, schema initialization and upgrade-safe additive tables, backup script.

## Architecture and business documentation
- [Software requirements, permission matrix, process and ER diagram](docs/SRS.md)
- [KRG legal research and approval checklist](docs/LEGAL.md)
- [Deployment, security, backup and limitations](docs/DEPLOYMENT.md)
- Backend: FastAPI + SQLite, scrypt password hashes, opaque cookie sessions, CSRF protection, parameterized SQL, scoped authorization, atomic transactions.
- Frontend: accessible responsive HTML/CSS and JavaScript with real API calls (no static fake dashboard data). Selected to allow a built and tested app in the available Python runtime instead of untested ASP.NET scaffolding.
- Development data lives in `data/realstate.db`, ignored by Git. Real data and uploaded files must remain private.

## Tests
```bash
python -m pip install httpx
python -m unittest discover -s tests -v
```
The tests run against a temporary DB; they cover identity/CSRF/scope, separate agent assignments, no overlapping lease, contract approvals, required fees/deposit, partial verified collections, idempotent invoicing, exact management fee basis, balanced ledger, reassignment, maintenance approvals and deposit close-out.

## Docker
```bash
docker compose up --build
```
Then open http://localhost:8000. Persistent storage is a named Docker volume. Use HTTPS, a separate fresh production database and the deployment checklist before exposing the service.
