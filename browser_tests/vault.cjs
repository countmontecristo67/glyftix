// Pure lifecycle checks with a simulated clock. No browser storage.
const assert = require("node:assert/strict");
global.crypto = require("node:crypto").webcrypto;
global.window = { addEventListener() {} };
global.location = new URL("https://chatgpt.com/c/first");
require("../extension/vault.js");
const vault = global.glyftixVault;
const payload = {
  action: "WARN",
  ranges: [[0, 1, "PERSON"]],
  masked: "[PERSON]",
};
const { session } = vault.state();
const key = vault.mask(session, "А", payload);
assert.equal(vault.mask(session, "А", payload), key);
assert.equal(vault.restore(session, key).restored, "А");
assert.equal(vault.mask(session, "Б", { ...payload, action: "BLOCK" }), null);
assert.equal(vault.mask(session, "Б", { ...payload, masked: "[EMAIL]" }), null);
const batch = {};
const one = vault.planImage(
  session,
  { fields: [{ kind: "PERSON", value: "В" }] },
  batch,
);
const two = vault.planImage(
  session,
  {
    fields: [
      { kind: "PERSON", value: "Г" },
      { kind: "PERSON", value: "В" },
    ],
  },
  batch,
);
assert.equal(one.aliases[0], two.aliases[1]);
assert.notEqual(one.aliases[0], two.aliases[0]);
assert.deepEqual(vault.scanOptions().aliases, [key]);
assert.ok(two.commit());
assert.equal(vault.restore(session, one.aliases[0]).restored, "В");
assert.equal(vault.restore(session, two.aliases[0]).restored, "Г");
// Source indices are Python code points even after a non-BMP character.
const original = "📎 А;А";
const repeated = vault.mask(session, original, {
  action: "MASK",
  ranges: [[2, 3, "PERSON"], [4, 5, "PERSON"]],
  masked: "📎 [PERSON];[PERSON]",
});
assert.equal(repeated, "📎 " + key + ";" + key);
assert.equal(vault.restore(session, repeated).restored, original);
const now = Date.now();
Date.now = () => now + 1800001;
assert.ok(vault.restore(session, key).error);
const next = vault.state().session;
assert.notEqual(next, session);
assert.ok(vault.restore(next, key).error);
for (let i = 0; i < 100; i++)
  assert.ok(vault.mask(next, String.fromCodePoint(i + 1040), payload));
assert.equal(vault.mask(next, "Q", payload), null);
vault.clear();
assert.equal(vault.state().count, 0);
console.log("Expiry, explicit deletion, reuse, limits and fallback OK");

// Simulate a delayed first turn, unrelated conversations, and a plain first send.
let clock = now;
Date.now = () => clock;
let turns = [];
global.document = { querySelectorAll: () => turns };
location.href = "https://chatgpt.com/?model=test";
const first = vault.state().session;
const marker = vault.mask(first, "В", payload);
location.href = "https://chatgpt.com/c/assigned";
assert.ok(vault.state().pending);
assert.deepEqual(vault.scanOptions(), {});
assert.equal(vault.mask(first, "Б", payload), null);
assert.ok(vault.restore(first, marker).error);
turns = [
  { textContent: "other", getClientRects: () => [1] },
  { textContent: marker, getClientRects: () => [1] },
];
clock += 12000;
location.href = "https://chatgpt.com/c/assigned/?model=test#last";
assert.equal(vault.restore(first, marker).restored, "В");
location.href = "https://chatgpt.com/c/different";
assert.notEqual(vault.state().session, first);
assert.equal(vault.state().count, 0);
location.pathname = "/";
const unconfirmed = vault.state().session;
vault.mask(unconfirmed, "Г", payload);
location.pathname = "/c/stale";
assert.ok(vault.state().pending);
clock += 60001;
assert.notEqual(vault.state().session, unconfirmed);
assert.ok(vault.scanOptions().reversible);
assert.equal(vault.state().count, 0);
location.pathname = "/";
const plain = vault.state().session;
vault.sent();
location.pathname = "/c/plain";
assert.equal(vault.state().session, plain);
vault.clear();
console.log("First-turn delay, isolation, timeout and unmasked first send OK");

// A first response may contain only an Excel viewer and no visible token.
location.pathname = "/";
turns = [];
const fileSession = vault.state().session;
const fileKey = vault.mask(fileSession, "Д", payload);
vault.attachment("glyftix-test.csv", [fileKey]);
location.pathname = "/c/sheet";
assert.ok(vault.state().pending);
clock += 90000;
assert.deepEqual(vault.downloadKeys(), [fileKey]);
assert.equal(vault.confirmDownload(fileSession, [marker]), false);
assert.ok(vault.restore(fileSession, fileKey).error);
assert.ok(vault.confirmDownload(fileSession, [fileKey]));
assert.equal(vault.restore(fileSession, fileKey).restored, "Д");
location.pathname = "/c/unrelated";
assert.equal(vault.confirmDownload(fileSession, [fileKey]), false);
vault.clear();
console.log("First XLSX: delayed confirmation and chat isolation OK");

const imageSession = vault.state().session;
const scan = {
  auditDevice: "local",
  fields: [
    { kind: "EMAIL", value: "demo@example.org" },
    { kind: "EMAIL", value: "demo@example.org" },
  ],
};
const plan = vault.planImage(imageSession, scan);
assert.equal(plan.aliases[0], plan.aliases[1]);
assert.equal(vault.state().count, 0);
assert.ok(plan.commit());
assert.equal(
  vault.restore(imageSession, plan.aliases[0]).restored,
  "demo@example.org",
);
assert.equal(vault.auditDevice(plan.aliases[0]), "local");
const stale = vault.planImage(imageSession, scan);
vault.clear();
assert.equal(stale.commit(), null);
assert.equal(vault.state().count, 0);
console.log("Image draft, reuse, commit and session isolation OK");
