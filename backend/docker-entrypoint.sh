#!/bin/sh
# Container entrypoint: wait for Postgres, seed demo data ONLY on an empty
# database, then start the API.
#
# seed.py TRUNCATEs every table before inserting, so running it against a
# populated database would wipe real data. The `users` table therefore acts
# as the emptiness probe: absent or zero rows = first boot = safe to seed.
set -e

python - <<'PY'
import os
import subprocess
import sys
import time

import psycopg

url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")

for attempt in range(60):
    try:
        with psycopg.connect(url) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT to_regclass('public.users')")
                users_table = cur.fetchone()[0]
                if users_table is None:
                    print("[entrypoint] empty database - running seed.py", flush=True)
                    sys.exit(subprocess.run([sys.executable, "seed.py"]).returncode)
                cur.execute("SELECT count(*) FROM users")
                count = cur.fetchone()[0]
                if count == 0:
                    print("[entrypoint] users table empty - running seed.py", flush=True)
                    sys.exit(subprocess.run([sys.executable, "seed.py"]).returncode)
                print(f"[entrypoint] database ready ({count} users) - skipping seed", flush=True)
                sys.exit(0)
    except psycopg.OperationalError:
        time.sleep(2)

print("[entrypoint] database never became ready", file=sys.stderr)
sys.exit(1)
PY

echo "[entrypoint] starting uvicorn on :8000"
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
