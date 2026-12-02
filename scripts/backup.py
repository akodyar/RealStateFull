"""Create a consistent online SQLite backup; verify integrity after copying."""
import argparse, sqlite3
from pathlib import Path
parser=argparse.ArgumentParser()
parser.add_argument("source")
parser.add_argument("destination")
args=parser.parse_args()
src=Path(args.source).resolve();dst=Path(args.destination).resolve()
if not src.exists() or dst.exists() or src==dst: raise SystemExit("Source must exist and destination must be a new path.")
dst.parent.mkdir(parents=True,exist_ok=True)
with sqlite3.connect(f"file:{src}?mode=ro",uri=True) as original, sqlite3.connect(dst) as backup:
    original.backup(backup)
    if backup.execute("PRAGMA integrity_check").fetchone()[0]!="ok": raise SystemExit("Backup failed integrity check.")
print("Verified backup:",dst)
