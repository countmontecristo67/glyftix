// Test the ephemeral transfer without Chrome, storage, or a native host.
const assert = require("node:assert/strict");
let listener, close;
global.chrome = {
  runtime: {
    id: "test",
    getManifest: () => ({
      content_scripts: [{ matches: ["https://chatgpt.com/*"] }],
    }),
    onMessage: {
      addListener(fn) {
        listener = fn;
      },
    },
  },
  tabs: {
    onRemoved: {
      addListener(fn) {
        close = fn;
      },
    },
  },
};
require("../extension/worker.js");
let now = 100;
Date.now = () => now;
const source = {
  id: "test",
  origin: "https://chatgpt.com",
  url: "https://chatgpt.com/",
  tab: { id: 8 },
  frameId: 0,
  documentId: "initial",
};
const target = { ...source, url: source.url + "c/created", documentId: "next" };
const entries = [["[PHONE_1_abcdefghijkl]", "synthetic"]];
function call(sender, op = "takeFirstSend", extra = {}) {
  let response;
  listener(
    { op, entries, expiry: now + 1800000, ...extra },
    sender,
    (value) => (response = value),
  );
  return response;
}
function send() {
  assert.equal(call(source, "firstSend"), true);
}
send();
assert.equal(call({ ...target, tab: { id: 9 } }), null);
assert.equal(call({ ...target, frameId: 1 }), undefined);
assert.equal(call({ ...target, origin: "https://claude.ai" }), undefined);
assert.equal(call(source), null);
assert.deepEqual(call(target).entries, entries);
assert.equal(call(target), null);
send();
assert.deepEqual(
  call({ ...target, url: source.url + "uc/guest-id" }).entries,
  entries,
);
send();
call(source, "bindFirstSend", { target: "/c/created" });
assert.equal(call({ ...target, url: source.url + "c/wrong" }), null);
send();
call(source, "bindFirstSend", { target: "/c/created" });
assert.deepEqual(call(target).entries, entries);
send();
now += 20001;
assert.equal(call(target), null);
send();
call(source, "cancelFirstSend");
assert.equal(call(target), null);
send();
close(8);
assert.equal(call(target), null);
send();
assert.equal(call({ ...target, url: source.url }), null);
assert.equal(call(target), null);
console.log(
  "First send: single use, tab, frame, origin, deadline, cancellation and close OK",
);
