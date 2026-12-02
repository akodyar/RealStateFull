"""Create a PostgreSQL custom-format backup using DATABASE_URL or PG* environment variables."""
import argparse, os, subprocess
from pathlib import Path

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination",type=Path)
    args=parser.parse_args()
    dst=args.destination.resolve()
    if dst.exists(): parser.error("Destination exists; refusing to overwrite it.")
    dst.parent.mkdir(parents=True,exist_ok=True)
    cmd=["pg_dump","--format=custom","--file",str(dst),"--no-password"]
    # Keep password out of command-line arguments. DATABASE_URL is parsed via psycopg.
    env=os.environ.copy()
    url=env.get("DATABASE_URL")
    if url:
        from psycopg.conninfo import conninfo_to_dict
        fields=conninfo_to_dict(url)
        for key,var in {"host":"PGHOST","port":"PGPORT","dbname":"PGDATABASE","user":"PGUSER","password":"PGPASSWORD","sslmode":"PGSSLMODE"}.items():
            if key in fields:env[var]=str(fields[key])
    if not env.get("PGDATABASE"):parser.error("Set DATABASE_URL or PGDATABASE and other PostgreSQL connection settings.")
    try:subprocess.run(cmd,env=env,check=True)
    except BaseException:
        dst.unlink(missing_ok=True)
        raise
    subprocess.run(["pg_restore","--list",str(dst)],stdout=subprocess.DEVNULL,check=True)
    print("Verified PostgreSQL archive:",dst)
if __name__=="__main__":main()
