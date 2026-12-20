"""Create and check a local PostgreSQL custom-format backup."""
import os
from datetime import datetime
from pathlib import Path
from shutil import which
import subprocess

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def main():
    load_dotenv(ROOT / ".env")
    if os.environ.get("MN_DB_ENGINE") != "postgresql":
        raise SystemExit("PostgreSQL is not enabled")
    tools = Path(os.environ.get("PG_BIN", r"C:\Program Files\PostgreSQL\15\bin"))
    dump = which("pg_dump") or tools / "pg_dump.exe"
    restore = which("pg_restore") or tools / "pg_restore.exe"
    folder = ROOT / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / datetime.now().strftime("mn_%Y%m%d_%H%M%S_%f.dump")
    staging = target.with_suffix(".partial")
    subprocess.run([
        dump, "-w", "-Fc", "-h", os.environ["MN_DB_HOST"], "-p", os.environ["MN_DB_PORT"],
        "-U", os.environ["MN_DB_USER"], "-d", os.environ["MN_DB_NAME"], "-f", staging,
    ], env={**os.environ, "PGPASSWORD": os.environ["MN_DB_PASSWORD"]}, check=True)
    subprocess.run([restore, "--file", os.devnull, staging], check=True)
    staging.rename(target)
    print("Backup:", target.name, target.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
