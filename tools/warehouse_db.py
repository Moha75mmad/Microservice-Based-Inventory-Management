"""Runs psql on the primary PostgreSQL instance. Every service has its own database."""
import subprocess

PRIMARY = "cnpg.io/cluster=warehouse-db,cnpg.io/instanceRole=primary"


def psql(database, *args, stdin=None):
    pod = subprocess.run(["kubectl", "get", "pod", "-l", PRIMARY, "-o", "name"], check=True, capture_output=True, text=True).stdout.split()
    if not pod:
        raise SystemExit("No primary PostgreSQL instance is running (kubectl get cluster warehouse-db).")
    command = ["kubectl", "exec", "-i", pod[0], "-c", "postgres", "--", "psql", "-d", database, "-v", "ON_ERROR_STOP=1", *args]
    done = subprocess.run(command, stdin=stdin or subprocess.DEVNULL, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"psql failed in {database}: {done.stderr.strip()}")
    return done.stdout.strip()
