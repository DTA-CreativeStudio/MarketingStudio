import fs from "node:fs";
import assert from "node:assert/strict";
const event = JSON.parse(
  fs.readFileSync(new URL("./event.json", import.meta.url)),
);
export function validateEvent(value) {
  assert.deepEqual(Object.keys(value).sort(), [...event.required].sort());
  for (const [name, rule] of Object.entries(event.properties)) {
    const field = value[name];
    if (rule.const) assert.equal(field, rule.const);
    if (rule.enum) assert.ok(rule.enum.includes(field));
    if (rule.type) assert.equal(typeof field, rule.type);
    if (rule.format === "uuid")
      assert.match(field, /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i);
    assert.ok(field.length);
  }
}
