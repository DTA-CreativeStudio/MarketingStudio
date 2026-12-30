# Runtime paths

Browser → Django authentication and CSRF → transaction-local actor → validated membership → scoped non-owner role → brand and tenant policies → project, immutable revision, review, request receipt and audit.

Transactional job plus outbox → Node dispatcher → Redis Streams → Python lease and cancellation checks → Pillow proof and PNG → atomic result and usage entry → acknowledgement. Redelivery compares the generation and version. Database state drives recovery if the stream is lost.

Private upload → uploader-bound quarantine → decoded and bounded image → tenant-local original hash and derivative → rights check on each read. PostgreSQL owns the bytes. Optional loopback SeaweedFS caches only private previews keyed by tenant, brand and hashes. A cache miss uses the database.

External source directory → validation → temporary private verification or separately authorized onboarding → draft policy → validation and human approval → internal activation or rollback. Campaign overrides cannot modify platform safety. Draft review never triggers publication.
