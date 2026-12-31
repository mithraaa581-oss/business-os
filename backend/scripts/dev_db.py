"""Run a private local PostgreSQL for development, no administrator rights needed.

    python scripts/dev_db.py start | stop | status

Uses the PostgreSQL binaries shipped in the `pgserver` package. Data lives
outside the project, because a cloud-synced folder can corrupt a database.
The first start creates the cluster with a random password and writes the
connection URLs to backend/.env.
"""

import os
import secrets
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

PORT = 54329
USER = "business_os"
BACKEND = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND / ".env"
HOME = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local/share") / "BusinessOS"
DATA = HOME / "pgdata"


def binary(name: str) -> str:
    spec = find_spec("pgserver")
    if spec is None or spec.origin is None:
        sys.exit("pgserver is not installed. Run: pip install -r requirements-dev.txt")
    suffix = ".exe" if os.name == "nt" else ""
    return str(Path(spec.origin).parent / "pginstall" / "bin" / (name + suffix))


def running() -> bool:
    result = subprocess.run([binary("pg_ctl"), "status", "-D", str(DATA)], capture_output=True)
    return result.returncode == 0


def write_env(password: str) -> None:
    base = f"postgresql+psycopg://{USER}:{password}@127.0.0.1:{PORT}"
    urls = {
        "DATABASE_URL": f"{base}/business_os",
        "TEST_DATABASE_URL": f"{base}/business_os_test",
    }
    source = ENV_FILE if ENV_FILE.exists() else BACKEND / ".env.example"
    lines = source.read_text(encoding="utf-8").splitlines()
    kept = [line for line in lines if line.split("=")[0] not in urls]
    ENV_FILE.write_text(
        "\n".join([*kept, "", *(f"{k}={v}" for k, v in urls.items())]) + "\n", encoding="utf-8"
    )


def create_cluster() -> str:
    password = secrets.token_urlsafe(24)
    HOME.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        pwfile = Path(tmp) / "pw"
        pwfile.write_text(password)
        subprocess.run(
            [binary("initdb"), "-D", str(DATA), "-U", USER, "-A", "scram-sha-256",
             f"--pwfile={pwfile}", "-E", "UTF8", "--locale=C"],
            check=True, stdout=subprocess.DEVNULL,
        )
    return password


def start() -> None:
    password = None
    if not (DATA / "PG_VERSION").exists():
        print(f"Creating a new database cluster in {DATA}")
        password = create_cluster()
        write_env(password)
    if running():
        print("PostgreSQL is already running.")
        return
    # The server inherits our output handles, so they must not be pipes.
    subprocess.run(
        [binary("pg_ctl"), "start", "-w", "-D", str(DATA), "-l", str(HOME / "postgres.log"),
         "-o", f"-p {PORT} -c listen_addresses=127.0.0.1"],
        check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    if password:
        import psycopg

        url = f"postgresql://{USER}:{password}@127.0.0.1:{PORT}/postgres"
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("CREATE DATABASE business_os")
            conn.execute("CREATE DATABASE business_os_test")
        print(f"Wrote connection settings to {ENV_FILE}")
    print(f"PostgreSQL is running on 127.0.0.1:{PORT}")


def stop() -> None:
    if not running():
        print("PostgreSQL is not running.")
        return
    subprocess.run([binary("pg_ctl"), "stop", "-w", "-m", "fast", "-D", str(DATA)], check=True)


def status() -> None:
    print(f"running on 127.0.0.1:{PORT}" if running() else "stopped")


if __name__ == "__main__":
    commands = {"start": start, "stop": stop, "status": status}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    commands[sys.argv[1]]()
