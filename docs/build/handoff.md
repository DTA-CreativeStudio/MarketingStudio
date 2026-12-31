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


## B21–B30 · local draft workflow

See ledger.md for each requirement, test location and remaining release checks. No signoff or publication is enabled. B31 is next for independent local work after checking its prerequisites.

1. Run `podman compose up -d`, activate the project virtual environment and run `python -m pip install -r requirements.txt`, then `python manage.py migrate --noinput`. Start the web service, dispatcher and worker as in README.md. Migration 0008 is additive. Preserve a database backup including the draft_export table and production records. For rollback stop the new worker, retain those tables and run the prior code. Avoid dropping private blobs. A crashed lease is reclaimed after five minutes and bounded at three claims.
2. In Orbit open Formats. Select a project before creating a scene. Upload manual references in Asset library first. Confirm rights, save a draft, choose an output, then Refresh proofs. Compare several completed proofs at native resolution. Refresh for a fresh link. Resolve the reported defect and save a revision before retrying. An actor sees only their own jobs. The output history retains local synthetic files.
3. For art use pixel rectangles [left,top,right,bottom] and a clean headline percentage. The fixture has no external provider. Save an initial version before editing with masks. Protected rectangles persist. For a carousel use an exact full-width strip and slide-local overlays. Page indices start at zero. Seams hides overlays, Swipe gives a scrolling proof, ZIP contains numbered lossless pages. For a chart set illustrative or link a verified claim ID and version. Text and ports remain editable in the source.
4. Storyboards use integer seconds, two zoom endpoints, a caption and script per shot. Windows system speech uses the installed default voice. Extend the shot if speech overruns it. Silent output still carries a silent audio stream except GIF. Use a short licensed PCM WAV with campaign and permission fields. A real presenter requires an original with explicit presenter rights. Private exports stay closed. Keep assets and any entered scripts confined to their authorized workspace.
5. Use widescreen decks and Letter documents at the supplied dimensions. Insert pages for overflow. Check native files in the destination editor before use. For email and landing pages use Compare on HTML for an isolated images-off preview and ZIP for the relative image files. No sending action exists.
6. For transfer, an owner confirms each public draft, lists other draft ID/version pairs under Include and queues Native. Review content, metadata and originals for privacy before transfer. Only synthetic or explicitly portable originals qualify. Inspect manifest.json for omissions. Import in another local brand with the same signing key. Missing originals skip affected sources. Rebind evidence, rights and consent locally. Use figma/*.svg as an interchange starting point, tokens.json and source/*.json for layout, preview/*.png for visual comparison. No external upload was performed.
7. Select a defect to focus its field. Only that field may change during the retry. Clear selection for ordinary edits. The three-attempt counter is revision-lineage scoped. A different reviewer can dispute or record a review with a note. A new revision requires review again. A numerical score or a rendered file never enables release.

## B21–B30 audit follow-up

These notes supersede the earlier limits where stated. Keep all release gates closed. Only synthetic originals and rollback-only private configuration checks were authorized. The existing 0008 migration is sufficient. Retain prior database backups, production rows and artifacts. Older proofs without a saved report are unverified. Re-render before artifact review.

- Use Formats to select scene output dimensions. Export fits the source into the selected size without distorting the logo. The PDF proof is still a separate raster layout. SVG retains text, rich runs and vector paths. Tagged images are converted to sRGB. A missing or invalid profile conversion requires a corrected source.
- Draw art masks or protected areas with the pointer or enter pixel rectangles directly. Choose an exact strip or one native tile per slide for a larger panorama. Keep tiles in background order. Slide moves change the local content. Select the page, save and queue PNG, Swipe or ZIP. Check boundaries with Seams enabled.
- In diagrams the arrow keys move focused nodes and Enter edits the label. Resolve port, crossing and label errors before output. For factual charts clear illustrative, set a verified claim and its version and use matching category and numeric values. Restore missing evidence locally after transfer.
- For media choose a fictional profile or a real original with the presenter permission recorded by a policy administrator. A voice or image model does not establish identity rights. Use shot trim and end trim, normalized zoom keys, separate track switches and custom caption timing. Split before customizing captions. Windows system speech is optional. Ducking follows the duration of synthesized speech. The presenter is a consistent still with motion and without lip sync.
- Word and PowerPoint charts contain editable workbooks. Inspect delivered Office pages in the destination editor. Chart styling, bullets, text metrics and page wrapping can differ from the PDF proof. The installed ONLYOFFICE and Windows PDF checks operate on ignored synthetic fixtures only.
- Export web bundles with ZIP for relative assets. Preview disables link targets, remote images and scripts. No send integration exists. Only import a campaign on the same signing installation. Native 1.2 retains ordered source, masked ancestor revisions, layout, checksums and sanitized PNG copies. It excludes credentials, extension fields, real presenter profiles, model-generated originals and campaign WAVs. Only transfer text already cleared for sharing. Check omissions and reset consent and claim bindings before reuse. Earlier 1.0 and 1.1 archives are read through the migration path.
- Select routine, commercial or flagship for the proposed quality threshold. The score is a deterministic diagnostic. Reviewers select the exact artifact and enter a note. Review decisions are independent from model findings and from release authorization.

### Optional local adapters

With no environment variables set the image and presenter use fixtures, critique is unavailable and speech defaults to silence. To test an operator-owned local bridge set STUDIO_MODEL_PORT and only the needed STUDIO_IMAGE_MODEL, STUDIO_PRESENTER_MODEL, STUDIO_SPEECH_MODEL or STUDIO_CRITIQUE_MODEL in both web and worker processes. Do not put credentials in drafts. Keep the bridge offline. A model name is a local alias. Changing it requires a new draft for affected rendering paths.

The adapter’s only network destination is 127.0.0.1 on the configured port. POST /v1/image, /v1/presenter, /v1/speech or /v1/critique receives a JSON object with task, model and input plus an Idempotency-Key. Honor that key for repeat submissions. Reply with the same model, nonnegative integer units and either png (base64 single-frame PNG), pcm24k (base64 mono signed 16-bit little-endian 24 kHz PCM) or findings (array of strings). Critique receives a reduced raster proof and artifact hash. Unsupported formats and failures remain visible. No external calls or live credential probes are performed. See studio/test_adapters.py for the local protocol fixture.

### Figma import checklist for a future authorized test

1. Use only a cleared synthetic archive. Check manifest hashes and missing licences. Keep the original ZIP unchanged.
2. In a separately authorized scratch file import the numbered SVG from figma/. Do not upload the native archive or any private originals.
3. Match the frame dimensions, order and coordinates to layout/ and tokens.json. Compare at native size to preview/. Inspect the logo, masks, rotation, clipping, arrows, labels and background seams.
4. Edit one text run and one path. Check fallback fonts, wrapping, embedded images and unsupported effects. Record any flattening or missing objects. Retain source/ as the editable authority.
5. Do not claim native .fig compatibility. This audit only checks local browser SVG rendering.

The corresponding requirement IDs, changed paths and commands are in the B21–B30 audit section of ledger.md. B31 remains next for independent work. No new migration or dependency is needed for the follow-up.

## B31–B40 local operations · 2026-12-31

Use Podman and run these commands from the workspace with the project virtual environment on PATH. provision.py initializes the two development login roles from the existing local .env on a fresh cluster. Use only the disposable local cluster. Browser checks require Chrome.

```powershell
podman compose up -d
python manage.py migrate
python provision.py
python manage.py test studio operations_browser test_inputs --noinput
python pilot.py
npm.cmd run lint
npm.cmd run build
node verify.mjs
python compatibility.py
```

Run python manage.py runserver 127.0.0.1:8031 --noreload and python worker.py in separate terminals. Keep the existing dispatcher running for project renders. Visit /operations after login. Test mail stays in .local/mail outside the test runner. Use the verification code in the newest local message. Signup and verify are POST /v1/signup and /v1/verify. Signup reserves an address for one hour. Verification creates the user, organization, membership, brand and 14-day trial atomically. Wake a suspended account through Operations. Export requested grants only the owner a current-brand snapshot of projects, drafts and asset inventory. Closed is terminal.

GET /v1/operations returns the current plan, role-appropriate panels and history. POST to the same endpoint with a fresh Idempotency-Key and op. Use the same key on transport retry. See studio/test_operations.py for request bodies. Use reviewFlow with name and steps to save reusable assignments. Update with id and base. Pass flow and flowVersion on a submission to pin that version. Each review takes a successful job, destination and ordered steps. In the form, 2,3/4 requires 2 and 3 before 4. The API also accepts a channel condition per step. Resubmit a fresh review after changes. UTC times without an offset in an ambiguous local hour are refused. The worker simulates delivery. Unknown requires reconcile, with evidence for manual handoff. Review the final preview. After manual dispatch the owner or publisher can download the ZIP containing the proof, caption and destination manifest. Record evidence to confirm it. A private release remains disabled.

CSV input accepts source,event,at,campaign,channel,variant,utm,measure,count,outcome. Include a UTC offset. Use opaque event IDs and a shared opaque outcome ID across touches. Qualified, consultation and conversion each count one outcome per measure in the window. Rates divide engagement by exposures and retained by views. A missing numerator or zero denominator yields unknown. Last recorded touch per outcome and measure within each period precedes filtering. The previous period has the same duration. Forget invalidates dependent recommendations. A human approves the regression comparison before staging. Staging uses deterministic 10% allocation. Promotion applies the reviewed instruction to future compilations. Rollback stops either stage.

Illustrative plan versions take effect at from inclusive and expire at to exclusive. Preview proration before changing terms. A held amount is unavailable until capture, adjustment or release. Ambiguous costs remain held for finance review. The worker expires abandoned holds after one hour. Never retry an uncertain charge blindly. Use sync on the original invoice reference. PAYSTACK_TEST_SECRET and optional PAYSTACK_TEST_PLAN are process environment values only. Leave them unset in routine development. Only isolated test keys are accepted. POST /v1/paystack/callback verifies the raw-body legacy Paystack signature and looks up the transaction again. Subscription cancellation requires the matching customer and plan. Do not enable a merchant account or expose the development server. No live, tax or jurisdiction approval is implied.

### Offline channel matrix checked 2026-12-31

The limits below are local adapter ceilings. Provider quotas, account permissions and app review must be rechecked before enabling any network transport. No OAuth grant, public post or live token is issued. Manual delivery is available for unsupported combinations.

|Account and reference|Fixture media|Required scope or task|Quota and approval gate|
|---|---|---|---|
|[LinkedIn member](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api)|PNG 5 MB|w_member_social|Application and member allocation, product access pending|
|[Instagram professional](https://developers.facebook.com/docs/graph-api/reference/shadow-ig-user/content_publishing_limit)|JPEG 8 MB|instagram_business_content_publish|Check account publishing limit and Meta app review|
|[X user](https://docs.x.com/fundamentals/rate-limits)|PNG 5 MB|tweet.write, tweet.read, users.read, media.write|Endpoint and user limits, developer access pending|
|[Facebook Page](https://developers.facebook.com/docs/graph-api/reference/page/videos)|PNG 4 MB|CREATE_CONTENT, pages_manage_posts, pages_read_engagement, pages_show_list|Page usage limits, Meta review pending|
|[YouTube channel](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert)|MP4, provider ceiling 256 GiB, studio export ceiling 32 MB|youtube.upload|Verify project upload quota and audit status|

Paystack references include [webhook signatures](https://paystack.com/docs/payments/webhooks/), [transactions](https://paystack.com/docs/api/transaction/) and [subscriptions](https://paystack.com/docs/api/subscription/). The pinned [server SDK](https://paystack.com/docs/v2/ke/developer-tools/server-sdks) verifies transactions after a signed local fixture passes validation. Dedicated signing keys, sandbox verification and merchant approval remain pending.

Migrations 0009–0011 are additive. Back up PostgreSQL before upgrading. Stop workers and API before reverting code. Leave the journal, proof functions and append-only production history intact. Reconcile open holds, deliveries and invoices before resuming. For the isolated pilot retain each run under .local/pilot, correct the source and rerun in a new directory. Use python pilot.py --review RUN_ID for synthetic proofs only. Private rehearsal decisions require authenticated Operations. A changes decision requires a fresh run. Never promote synthetic artwork or placeholder contacts. No private material belongs in Git. Next independent slice is B41 after checking its prerequisites. See ledger for gates.

### B31 through B40 owner decisions and recovery, 2026-12-31

Use the preceding commands with migration 0012_controls applied and the pinned dependencies in requirements.txt. Migration 0012 adds a scoped encrypted grant table and journal indexes, orders dependent publications and routes invoice callbacks to the current owner. Check existing duplicate order and alias references before applying unique indexes. Resolve any conflict against the original evidence. Never delete journal history to force migration. Preserve backups of the pre-upgrade database and stop schedulers before restoring matching code and schema. Re-review old proofs if their binding predates the project field. For uncertain outcomes reconcile the original reference before retrying.

Each channel uses a local request builder with a simulated grant. Refresh rotates the scoped secret and disconnect destroys it. Do not substitute live tokens or enable a network sender. Offline contracts include [LinkedIn images](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/images-api), [Facebook Page photos](https://developers.facebook.com/docs/graph-api/reference/page/photos/) and [X media](https://docs.x.com/xdks/typescript/reference/clients/media). Link ordered posts with after on the same destination. A blocked successor waits for confirmation of the previous post. Cancel and resubmit if that predecessor can never complete. No receipt means no confirmation. Use manual handoff for unsupported formats or permissions. Analytics accepts CSV and explicitly permitted platformMetrics, webConversion and crmEvent batches. Keep event and outcome identifiers opaque. Deletion withdraws the event from dashboards and recommendations while retaining immutable history for replay protection.

For private verification on a disposable database without an existing private tenant, set DTA_INPUT_DIR to the private input directory outside Git. Run python pilot.py --private "$env:DTA_INPUT_DIR" and set DTA_PILOT_RUN to the printed run UUID. Run python private_check.py for rollback-only import, policy comparison, file hashes and tenant checks. No signoff is recorded. To review persistently, provision a dedicated local owner via python manage.py createsuperuser, set STUDIO_OWNER to that username and run python -m studio.setup private. Keep demo users separate. Open /operations as the DTA owner, enter the run ID and inspect all files under .local/pilot/RUN_ID, including each tile, clip, slide and contact line. Record each of eight decisions with fixes and defects. A changes decision requires a new run. Reconfirm contacts and attest only after full inspection. Internal signoff and the five simulated receipts are separate actions. Neither grants distribution rights. Keep placeholder logos, type, audio and presenter blocked.

The trial lasts 14 days. Failed renewal allows three days of grace. Returning from export or suspension restores the earlier time limit or subsequent billing restriction. Usage captures customer rates separately from provider cost. The current brand export excludes credentials and binary assets. Prices and test credits are illustrative. Keep PAYSTACK_TEST_NETWORK unset. Use signed local fixtures only. The timestamped signature uses PAYSTACK_TEST_WEBHOOK_SECRET when configured. No test keys are required for the suite. [Payment requests](https://paystack.com/docs/api/payment-request/) remain drafts without notifications. Reconcile finance exceptions against the authoritative reference and record the reason for resolution. Closing an exception does not reverse a charge or restore access. No external sandbox, tax, merchant or publishing approval has been granted.
