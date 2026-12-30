# Marketing Studio

Loopback development on Windows with Python 3.13.7, Node 26.15.1, Podman 5.8.3 and podman-compose 1.6.0. Install those tools and start a Podman machine. In PowerShell run

```powershell
python sources.py
.\bootstrap.ps1
$env:Path = "$PWD\.venv\Scripts;$env:Path"
npm.cmd run web
```

In two other terminals run `npm.cmd run dispatch` and `.venv\Scripts\python worker.py`. Open http://127.0.0.1:8031 and check /v1/health. Web serves the API on the same origin. Optional standalone API uses 8032. Sign in as creator, reviewer or owner with DEMO_PASSWORD from ignored .env. Open Orbit, create a brief, choose both image layers, save, render, close Jobs and request review. Sign in as reviewer to decide. No publishing. Local accounts share a password for tests only. Never expose this stack.

Postgres 55438, Redis 56389, SeaweedFS S3 19090 and Mailpit 18025 / SMTP 11025. Stop app terminals with Ctrl+C then run `podman compose -p marketingstudio stop`. Keep volumes and .env together. Back up using pg_dump -Fc over loopback with credentials from .env in a protected environment. Restore into a separate empty database with pg_restore --no-owner after provisioning studio_app, studio_gateway and studio_dispatch, then run migrations and compare revision and blob digests before switching. Do not downgrade in place.

For a private draft use an independent Django account created by an operator. Set STUDIO_OWNER and DTA_INPUT_DIR in the process environment and run `python -m studio.setup private`. Missing original assets block activation. Never assign a synthetic identity to private data.

Run npm test, npm run build and npm run lint in the activated environment. Regenerate contracts with python generate.py and ruff format event.py. Run python browser_test.py in the activated environment with Google Chrome installed. It starts its own processes, writes ignored synthetic proofs and retains a sample project. Stop other workers first. Dead jobs appear in Jobs. Restore missing rights or correct the source and retry. Invalid envelopes go to studio.dead.

## Local checks and recovery

Run the following in PowerShell after bootstrap. Stop any independently running dispatcher and worker before the browser test so the cancellation scenario controls when dispatch starts.

```powershell
$env:Path = "$PWD\.venv\Scripts;$env:Path"
python probe.py
npm.cmd run build
npm.cmd run lint
npm.cmd test
python browser_test.py
python restore_check.py
python guard.py
```

The default preview store is PostgreSQL. Set PREVIEW_STORE=s3 in ignored .env to cache derivatives in the local SeaweedFS service. Original data remains in the database. The integration test uploads a synthetic derivative to its own tenant path, checks private reads, rejects an anonymous read and removes that derivative.

The current private verification path is `python private_check.py` with DTA_INPUT_DIR pointing to the external five-file directory. Use it only on the demo stack. It rolls back the import. Persistent private onboarding and real brand exports are outside this pass.

The v1 compatibility baseline is contracts/v1.lock.json. Keep existing consumers on v1 and add versioned paths or schemas when making incompatible changes. Do not refresh the baseline to silence a failure. See [the audit](docs/build/ledger.md) for evidence and outstanding checks.
