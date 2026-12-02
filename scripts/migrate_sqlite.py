"""Import an earlier RealStateFull SQLite database into an EMPTY PostgreSQL database.
The source is opened read-only. Stop both application versions before migrating.
PostgreSQL credentials come from DATABASE_URL or standard PG* environment variables.
"""
import argparse
import sqlite3
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db import db, ROOT, one, NO_ID

TABLES = [
    "users", "user_roles", "properties", "units", "assignments", "applications", "favorites",
    "legal_templates", "contracts", "contract_events", "deposits", "services", "readings",
    "invoices", "payments", "allocations", "fee_rules", "ledger", "maintenance", "settlements",
    "notices", "audit", "documents", "management_bases", "contract_fee_rules",
]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path,help="Path of former SQLite database")
    args=parser.parse_args()
    if not args.source.is_file(): parser.error("The source SQLite file does not exist.")
    source=sqlite3.connect(args.source.resolve().as_uri()+"?mode=ro",uri=True)
    source.row_factory=sqlite3.Row
    try:
        if source.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
            raise RuntimeError("Source database did not pass integrity_check.")
        existing={r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        with db(True) as target:
            target.executescript((ROOT/"schema.sql").read_text())
            if any(one(target,f"SELECT 1 AS present FROM {table} LIMIT 1") for table in TABLES):
                raise RuntimeError("Target PostgreSQL database must be empty; no data was replaced.")
            for table in TABLES:
                if table not in existing: continue
                ordering="" if table in NO_ID else " ORDER BY id"
                rows=source.execute(f"SELECT * FROM {table}{ordering}").fetchall()
                # Identifiers are restricted to the known PostgreSQL schema.
                known=target.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=?",(table,))
                allowed={x["column_name"] for x in known}
                for row in rows:
                    cols=list(row.keys())
                    if any(c not in allowed for c in cols):
                        raise RuntimeError(f"Unknown column in {table}; migration stopped.")
                    target.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",tuple(row))
                if table not in NO_ID:
                    # Explicitly imported IDs must not collide with future identity values.
                    target.execute(f"SELECT setval(pg_get_serial_sequence('{table}','id'), COALESCE(MAX(id),1), MAX(id) IS NOT NULL) FROM {table}")
                count=one(target,f"SELECT count(*) AS n FROM {table}")["n"]
                if count!=len(rows): raise RuntimeError(f"Row count mismatch: {table}")
                print(f"{table}: {count}")
            # Sessions are intentionally omitted: everyone signs in again.
        print("Migration complete; source preserved. Sessions were not copied. Review/validate before going live.")
    finally:source.close()

if __name__=="__main__": main()
