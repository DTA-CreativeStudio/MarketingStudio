# B01–B10 handoff

The [acceptance audit](ledger.md) records requirements, implementation paths, test methods, failures and corrections for each prompt. The next shared development prompt is B11. This is local development evidence only.

## Owner decisions for this pass

- Real branding stays blocked. Synthetic light, dark and icon originals passed. Actual binaries, permission, rights and original color verification remain outstanding.
- Keep confidential source imports temporary. The five-file check rolled back. No persistent private tenant or operator was provisioned.
- Leave hosted CI pending. No commits or pushes without explicit permission. Use Podman for local infrastructure.

## Recovery and follow-up

Follow [README](../../README.md). Migrations 0001 through 0004 cover the initial schema, restricted runtime roles, review authority and scope boundaries. Reuse .env with the existing volumes. After migration use provision.py to configure service logins. Roll forward with a corrective migration or restore a protected backup into a separate cluster before switching. Never downgrade over the live data directory. The disposable restore test uses a network-isolated instance and removes only its own test container.

Expired support access was tested by moving the deadline into the past in the test database. The suite exercises concurrent connection reuse and backpressure. Extended load tests and manual assistive-technology signoff are later release work. Hosted CI, fresh-machine installation and production integration are unverified. No publication connector is present.
