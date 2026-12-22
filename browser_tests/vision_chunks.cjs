// Service worker receives bounded, ordered pieces scoped to one request.
const assert = require("node:assert/strict");
const requests = [];
const listeners = [];
let receive, disconnect;
const channel = {
  onMessage: { addListener: (fn) => (receive = fn) },
  onDisconnect: { addListener: (fn) => (disconnect = fn) },
  postMessage: (msg) => requests.push(msg),
};
global.chrome = {
  runtime: {
    id: "test",
    getManifest: () => ({
      content_scripts: [{ matches: ["https://chatgpt.com/*"] }],
    }),
    getURL: (path) => "chrome-extension://test/" + path,
    connectNative: () => channel,
    onMessage: { addListener: (fn) => listeners.push(fn) },
  },
  tabs: { onRemoved: { addListener() {} } },
};
require("../extension/worker.js");
const replies = [];
function start() {
  const id = requests.length;
  listeners[0](
    { op: "vision", encoded: "input" },
    { id: "test", origin: "https://chatgpt.com", frameId: 0 },
    (response) => {
      replies[id] = response;
    },
  );
  assert.equal(requests[id].chunks, true);
  return requests[id].id;
}
const a = start(),
  b = start();
receive({ id: a, offset: 0, piece: "aaaa" });
receive({ id: b, offset: 0, piece: "bbbb" });
assert.equal(replies.length, 0);
receive({ id: a, offset: 4, piece: "cccc" });
receive({ id: b, total: 4, encoded: "", count: 2 });
receive({ id: a, total: 8, encoded: "", count: 1 });
assert.deepEqual(
  replies.map((r) => r.encoded),
  ["aaaacccc", "bbbb"],
);
const c = start();
receive({ id: c, offset: 1, piece: "bad" });
assert.ok(replies[2].error);
const d = start();
receive({ id: d, offset: 0, piece: "abcd" });
receive({ id: d, total: 8 });
assert.ok(replies[3].error);
const e = start();
receive({ id: e, offset: 0, piece: "abcd" });
disconnect();
assert.ok(replies[4].error);
console.log(
  "Vision chunks: per-request ordering, missing data and disconnect OK",
);
