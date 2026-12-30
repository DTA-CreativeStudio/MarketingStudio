# B01–B10 handoff

The [acceptance audit](ledger.md) records requirements, implementation paths, test methods, failures and corrections for each prompt. The B11 through B20 section below supersedes this earlier handoff. This is local development evidence only.

## Owner decisions for this pass

- Real branding stays blocked. Synthetic light, dark and icon originals passed. Actual binaries, permission, rights and original color verification remain outstanding.
- Keep confidential source imports temporary. The five-file check rolled back. No persistent private tenant or operator was provisioned.
- Leave hosted CI pending. No commits or pushes without explicit permission. Use Podman for local infrastructure.

## Recovery and follow-up

Follow [README](../../README.md). Migrations 0001 through 0004 cover the initial schema, restricted runtime roles, review authority and scope boundaries. Reuse .env with the existing volumes. After migration use provision.py to configure service logins. Roll forward with a corrective migration or restore a protected backup into a separate cluster before switching. Never downgrade over the live data directory. The disposable restore test uses a network-isolated instance and removes only its own test container.

Expired support access was tested by moving the deadline into the past in the test database. The suite exercises concurrent connection reuse and backpressure. Extended load tests and manual assistive-technology signoff are later release work. Hosted CI, fresh-machine installation and production integration are unverified. No publication connector is present.

## B11 through B20 handoff

Local development only. The ledger records requirement IDs, paths, verification and gaps. Migration 0005 is additive. Start the existing Podman Compose stack and run the following in PowerShell from the repository root.

```powershell
$env:Path = "$PWD\.venv\Scripts;$env:Path"
python manage.py migrate --noinput
npm.cmd run web
```

Use the existing dispatcher and worker terminals described in README.md for rendering. In Orbit, Production opens the source inspector, calendar, brief previews, research queues, prompts, local providers, concepts, copy and brand templates. Use an owner for transfers and prompts, and another reviewer for decisions. Export only permitted records. Set permission to Yes and select the asset and policy IDs. In another tenant upload the signed JSON, inspect conflicts and confirm to create copies. Deletion removes the source from retrieval and invalidates dependent evidence. Historical versions remain for audit.

Create a plan using an IANA zone. Enter local times without an offset or an explicit ISO instant. Reload after a stale schedule conflict. Preview a brief, select valid row numbers and process them. Use a claim reference array such as `[{"id":"source UUID","version":1}]`. Mark conflicting references with `contradicts` and include a short `quote` only where permitted. Pick an approved prompt revision and match its task, channel, budget and audience to the brief row. Advance to a checkpoint, choose a concept and finish the draft. Manual items accept handoffs without a provider. Reconcile unknown provider requests with Poll before any resubmission. No live credentials are accepted.

Open Layer editor on a saved graphic. Use arrows to move and Shift with arrows to resize. Use the lower-right handle for pointer resizing. Ctrl+Z, Ctrl+Y and Ctrl+D undo, redo and duplicate. Edits autosave a new revision. Keep the same tab to recover interrupted edits. Compare conflicts before choosing a base. Reflow preserves changed layer geometry until Use layout defaults is selected. Inspect overflow and the saved first-page proof before review.

Keep private inputs external. Use private_check.py only on the demo stack. Persistent onboarding, live research, provider calls, production publishing, hosted CI, real original assets and release signoff remain outside this verification. B21 is next in sequence for independent local work. Recheck these open gates before enabling any dependent live path.

Local verification passed 37 backend tests, contract compatibility, lint, TypeScript build, Chrome and the rollback-only private check. See the ledger for exact commands and the outstanding release checks.

## Gap audit follow-up

The audit section in ledger.md supersedes the initial pass. Apply migrations through 0007 before starting the API and worker. The earlier 0005 instructions still use the same migrate command. Run to checkpoint queues the current workflow version. Leave worker.py running. Returning to Concepts shows the committed state. Duplicate or obsolete commands cannot consume the same step twice. A failed or canceled run remains in history. Review its inputs before starting another. The offline usage totals are simulated units.

Set metadata.concepts to a list of aliases and select Include concept aliases for related retrieval. To import an archive, preview it with the operator and destination that will confirm it. Review all conflicts before copying. Use Calendar to select a month and confirm approved-art exceptions individually. Under Briefs, resume a draft or correct only the failed rows. A changed source requires a fresh review. Under Copy, link verified claim IDs and versions to the affected channel and preserve their source links. The signature is invalidated when a referenced version changes.

Use Preview page for a measured render of the current page. Saved page proofs are available under the project page endpoint. The queued draft PNG remains a first-page operation. In a conflict, compare and either use the saved revision or create a new one with the local edits. Missing or expired originals block rendering until the underlying rights issue is resolved. Provision no real private tenant for these checks. The private policy, creative, scheduled slot, template and copy approval gates remain closed. Only the isolated synthetic approval regression opts in to testing the earlier activation path.

The owner kept external research and live modalities disabled. The source adapter uses local permitted evidence. Provider simulations have no external side effects. Platform or tenant credential availability can be tested through process environment aliases without entering secrets in a form. No account authentication, credential transmission or billing is performed. Synthetic originals and the bundled font remain the only verified assets. Manual screen-reader signoff and real creative approval remain open.

Final local results supersede the earlier totals. All 51 tests passed, along with the expanded Chrome flow, Node envelope, compatibility, lint, TypeScript build, privacy guard, diff check and 576-case private rollback. See the gap audit in ledger.md for regression names and boundaries. B21 remains the next independent prompt.
