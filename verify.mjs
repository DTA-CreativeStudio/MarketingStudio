import { validateEvent } from "./contracts/check.mjs";
import assert from "node:assert/strict";
import fs from "node:fs";
import { randomUUID } from "node:crypto";
import { spawnSync } from "node:child_process";
const schema = JSON.parse(fs.readFileSync("contracts/event.json"));
const expected =
  "schemaVersion eventId tenantId brandId jobId traceId kind idempotencyKey".split(
    " ",
  );
assert.deepEqual(schema.required, expected);
assert.equal(schema.properties.schemaVersion.const, "1.0");
assert.deepEqual(schema.properties.kind.enum, [
  "thumbnail.requested",
  "render.requested",
]);
const sample = Object.fromEntries(expected.map((k) => [k, randomUUID()]));
sample.kind = "render.requested";
sample.schemaVersion = "1.0";
validateEvent(sample);
assert.throws(() => validateEvent({ ...sample, schemaVersion: "2.0" }));
assert.throws(() => validateEvent({ ...sample, eventId: null }));
const response = spawnSync(
  "python",
  [
    "-c",
    "import json,sys;from event import validate_event;validate_event(json.load(sys.stdin))",
  ],
  { input: JSON.stringify(sample) },
);
assert.equal(response.status, 0, response.stderr.toString());
console.log("Envelope accepted");
