# RealStateFull — Rental-only requirements and design
Version 1.0 | Scope: Kurdistan Region of Iraq | 2026-12-02

## Goals and constraints
One modular application for listing, rental applications, independently assigned brokerage/management, contract approvals, deposit custody records, recurring rent/services, verified receipts, maintenance, reports, and close-out. No sale workflows. Each building can contain independently listed units. Every financial amount is stored as integer hundredths of its currency; never sum currencies into one number. No funds custody or live gateway is implied.

## Authorization matrix
| Operation | Owner | Renter | Agent | Admin |
|---|---|---|---|---|
| View public listings | Yes | Yes | Yes | Yes |
| Register property | Own | No | No (assigned after creation) | For administration |
| Verify/publish property | Publish own verified | No | Publish assigned brokerage | Verify/publish |
| Apply/viewing/favourite | As renter role | Own | Review assigned brokerage | Review |
| Assign broker/manager | Own | No | No (assignment required) | Yes |
| Prepare contract | Own | No | Assigned brokerage | Yes |
| Approve terms | Own | Own | No impersonation | No impersonation |
| Legal formalities | Own, evidence | Own, evidence | Assigned brokerage, evidence | Review |
| Activate/close | Own subject to gates | No | Authorized brokerage | Review and act |
| View invoices | Own property | Own invoices | Assigned manager or broker as relevant | All |
| Submit payments | Own payable invoices | Own payable invoices | Own invoices | No impersonation |
| Verify collections | Own property | No | Assigned collection authority | All |
| Manage maintenance | Own | Report own | Assigned manager | All |
| Configure fees/templates/users | No | No | No | Yes |
| Reports/audit | Scoped reports | Own | Assigned | All |
Multiple roles are allowed; server enforces actual roles and IDs. System Agent is a normal agent flagged as internal, never automatically an administrator.

## Workflows
1. Owner registers building/unit, admin verifies evidence, owner publishes or assigns broker. Public search exposes only listing fields.
2. Renter applies/requests viewing. Owner or broker reviews. Contract created with agreed terms and versioned template, approvals from actual parties, physical signature/reference evidence, formalities reviewed, deposit and agreed fee invoices verified. Activation locks unit scope against overlapping contracts, withdraws listing, creates first-period invoices.
3. Manager assignment is independent of broker; superseded assignments remain in history and are not used to retroactively change commissions.
4. Monthly billing runs idempotently on a schedule; fixed services and meter-derived amounts are separated. Payer submits cash/bank evidence, authorized collector verifies and allocates payment in one transaction. Duplicate reference, wrong payer/currency and over-allocation are rejected. Ledger entries balance per event; collected rent management fees exclude deposit and utilities.
5. Renter reports issue; manager assesses, requests owner approval, completes repair. Approved payable maintenance is invoiced to agreed responsible party.
6. Close-out is a manual, legally reviewed process: final balances, inspection, documented deposit refund/deduction, settlement, then release unit. Contract expiration is not an eviction.
7. Contract amendments and renewals require fresh approval; preserve previous agreements.

## Architecture
FastAPI/Python modular monolith with OpenAPI, PostgreSQL transactional database (identity primary keys, foreign keys, advisory transaction locking and exact integer financial arithmetic), and a responsive React client localized in Kurdish Sorani with RTL. Deploy with the provided Docker Compose configuration or a separately provisioned PostgreSQL server; validate the deployed driver and load/concurrency characteristics before production. Auth uses salted scrypt, opaque expiring sessions, CSRF token, server permission checks, parameterized SQL, persistent audit. Deploy behind HTTPS, set secure cookie and production mode, restrict docs, establish backups. See README and production checklist.

## ER diagram
```mermaid
erDiagram
 USERS ||--o{ USER_ROLES : has
 USERS ||--o{ PROPERTIES : owns
 PROPERTIES ||--o{ UNITS : contains
 UNITS ||--o{ ASSIGNMENTS : authorizes
 USERS ||--o{ ASSIGNMENTS : assigned
 UNITS ||--o{ APPLICATIONS : receives
 USERS ||--o{ APPLICATIONS : submits
 UNITS ||--o{ CONTRACTS : leases
 USERS ||--o{ CONTRACTS : rents
 LEGAL_TEMPLATES ||--o{ CONTRACTS : governs
 CONTRACTS ||--o{ CONTRACT_EVENTS : preserves
 CONTRACTS ||--o{ DEPOSITS : holds
 CONTRACTS ||--o{ SERVICES : configures
 SERVICES ||--o{ READINGS : measures
 CONTRACTS ||--o{ INVOICES : generates
 USERS ||--o{ INVOICES : owes
 INVOICES ||--o{ ALLOCATIONS : receives
 PAYMENTS ||--o{ ALLOCATIONS : applies
 PAYMENTS ||--o{ LEDGER : records
 FEE_RULES ||--o{ INVOICES : snapshots
 CONTRACTS ||--o{ MAINTENANCE : has
 CONTRACTS ||--o{ SETTLEMENTS : reconciles
 USERS ||--o{ NOTIFICATIONS : receives
 USERS ||--o{ AUDIT : acts
```

## Implementation sequence
1. Schema, auth, role checks; 2. Properties, listings, assignments and applications; 3. contract and deposit lifecycle; 4. recurring services, payments, commissions and ledger; 5. maintenance, dashboards and reporting; 6. localization, notifications/PWA; 7. integration tests and deployment. Scope and remaining operational prerequisites are documented in README rather than claiming certification.

## Functional references
- Buildium: https://www.buildium.com/ (leasing, resident portals, payment tracking and maintenance)
- Avail: https://www.avail.co/wp-content/uploads/2019/07/HowTenantsCanUseAvail-2-4.pdf (simple renter journey)
Original visual design and implementation, not a copy.
