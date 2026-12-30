import { validateEvent } from "./contracts/check.mjs";
import pg from "pg";
import { createClient } from "redis";
import { setTimeout as delay } from "node:timers/promises";
const sql = new pg.Client({
  host: "127.0.0.1",
  port: 55438,
  user: "studio_dispatch",
  database: process.env.STUDIO_TEST_DB?.startsWith("test_")
    ? process.env.STUDIO_TEST_DB
    : "postgres",
  password: process.env.DISPATCH_PASSWORD,
});
const stream = process.env.STUDIO_STREAM || "studio";
const redis = createClient({
  url: "redis://127.0.0.1:56389",
  disableOfflineQueue: true,
});
redis.on("error", () => console.error("Redis unavailable"));
await sql.connect();
await redis.connect();
async function dispatch() {
  await sql.query("BEGIN");
  try {
    // Limit delivery per tenant so a burst cannot monopolize the stream.
    const { rows } = await sql.query(`WITH candidates AS (
 SELECT o.id,row_number() OVER(PARTITION BY o.t ORDER BY o.sent NULLS FIRST,j.created,o.id) n
 FROM outbox o JOIN job j ON (o.t,o.b,o.j)=(j.t,j.b,j.id)
 WHERE o.generation=j.generation AND
 ((j.state='queued' AND (o.sent IS NULL OR o.sent<now()-interval '60 seconds'))
 OR (j.state='running' AND j.lease<now() AND o.sent<now()-interval '30 seconds')))
 SELECT o.*,j.kind,j.key FROM candidates c JOIN outbox o USING(id)
 JOIN job j ON (o.t,o.b,o.j)=(j.t,j.b,j.id) WHERE c.n<=2 ORDER BY c.n,o.sent NULLS FIRST,j.created,o.id LIMIT 64 FOR UPDATE OF o SKIP LOCKED`);
    for (const row of rows) {
      const event = {
        schemaVersion: "1.0",
        eventId: row.id,
        tenantId: row.t,
        brandId: row.b,
        jobId: row.j,
        traceId: row.trace,
        kind: row.kind + ".requested",
        idempotencyKey: row.key,
      };
      validateEvent(event);
      await redis.xAdd(stream, "*", { body: JSON.stringify(event) });
      await sql.query("UPDATE outbox SET sent=now() WHERE id=$1", [row.id]);
    }
    await sql.query("COMMIT");
  } catch (e) {
    await sql.query("ROLLBACK");
    throw e;
  }
}
do {
  try {
    await dispatch();
  } catch (err) {
    if (process.argv.includes("--once")) throw err;
    console.error("Dispatch failed", err.code || err.name);
    await delay(1500);
  }
  if (process.argv.includes("--once")) break;
  await delay(500);
} while (true);
await redis.quit();
await sql.end();
