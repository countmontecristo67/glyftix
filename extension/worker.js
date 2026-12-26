// Only the extension's own popup and isolated content scripts can request scans.
const allowed = chrome.runtime
  .getManifest()
  .content_scripts[0].matches.map((s) => new URL(s).origin);
let port,
  serial = 0;
const waiting = new Map();
const offline = {
  error: "Нет связи с glyftix. Проверьте локальный обработчик Web.",
};
function connect() {
  const channel = chrome.runtime.connectNative("org.glyftix.personal");
  channel.onMessage.addListener(({ id, ...result }) => {
    if (channel === port) waiting.get(id)?.(result);
  });
  channel.onDisconnect.addListener(() => {
    void chrome.runtime.lastError;
    if (channel !== port) return;
    port = null;
    for (const finish of waiting.values()) finish(offline);
    waiting.clear();
  });
  return channel;
}
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  const docs = sender.url === chrome.runtime.getURL("documents.html");
  const setup = sender.url === chrome.runtime.getURL("device.html");
  if (
    sender.id !== chrome.runtime.id ||
    !(
      setup ||
      docs ||
      sender.url === chrome.runtime.getURL("popup.html") ||
      allowed.includes(sender.origin)
    )
  )
    return;
  const vision =
    msg.op === "vision" &&
    allowed.includes(sender.origin) &&
    sender.frameId === 0;
  if (
    sender.origin === "https://chatgpt.com" &&
    sender.frameId === 0 &&
    ["wait-reply", "save-reply", "save-blob"].includes(msg.op)
  ) {
    chrome.runtime
      .sendNativeMessage("org.glyftix.personal", msg)
      .then(reply, () => reply(offline));
    return true;
  }
  if (
    sender.origin === "https://chatgpt.com" &&
    sender.frameId === 0 &&
    ["read-table", "write-table"].includes(msg.op) &&
    ["xlsx", "csv", "tsv"].includes(msg.kind)
  ) {
    const payload =
      msg.op === "read-table"
        ? { op: msg.op, kind: msg.kind, encoded: msg.encoded }
        : {
            op: msg.op,
            kind: msg.kind,
            text: msg.text,
            delimiter: msg.delimiter,
          };
    chrome.runtime
      .sendNativeMessage("org.glyftix.personal", payload)
      .then(reply, () => reply(offline));
    return true;
  }
  if (
    !vision &&
    msg.op !== "status" &&
    !(setup && msg.op === "connect-device") &&
    !(
      msg.op === "restored" &&
      sender.frameId === 0 &&
      allowed.includes(sender.origin)
    ) &&
    !(msg.op === "incident" && (docs || allowed.includes(sender.origin))) &&
    !(msg.op === "scan" && typeof msg.text === "string")
  )
    return;
  if (msg.text?.length > 12000) {
    reply({ error: "До 12 000 символов за проверку." });
    return;
  }
  const id = ++serial;
  const timer = setTimeout(
    () => {
      waiting.delete(id);
      reply(offline);
    },
    vision ? 65000 : 10000,
  );
  let data = "";
  waiting.set(id, (result) => {
    if ("piece" in result) {
      if (
        vision &&
        result.offset === data.length &&
        typeof result.piece === "string" &&
        result.piece.length > 0 &&
        data.length + result.piece.length <= 5592408
      ) {
        data += result.piece;
        return;
      }
      result = offline;
    } else if (data || "total" in result) {
      if (!data || data.length !== result.total) result = offline;
      else result.encoded = data;
    }
    waiting.delete(id);
    clearTimeout(timer);
    reply(result);
  });
  try {
    port ??= connect();
    const site = docs
      ? msg.verify
        ? null
        : "documents"
      : allowed.includes(sender.origin)
        ? new URL(sender.origin).hostname
        : null;
    port.postMessage(
      vision
        ? {
            id,
            op: "vision",
            site,
            encoded: msg.encoded,
            chunks: true,
            reversible: msg.reversible === true,
          }
        : msg.op === "connect-device"
          ? { id, op: msg.op, config: msg.config }
          : msg.op === "restored"
            ? {
                id,
                op: msg.op,
                site,
                kinds: msg.kinds,
                auditDevice: msg.auditDevice,
              }
            : msg.op === "incident"
              ? { id, op: msg.op, site, event: msg.event, flag: msg.flag }
              : {
                  id,
                  op: msg.op,
                  site,
                  text: msg.text,
                  ...(msg.table === true ? { table: true } : {}),
                  reversible: msg.reversible === true,
                  aliases: msg.aliases,
                },
    );
  } catch {
    waiting.get(id)(offline);
    waiting.delete(id);
    port = null;
  }
  return true;
});

// One-shot transfer for the first chat send across a full navigation.
// Never persist the entries or forward them to the native host.
const firstSends = new Map();
function dropFirstSend(tabId) {
  clearTimeout(firstSends.get(tabId)?.timer);
  firstSends.delete(tabId);
}
chrome.tabs.onRemoved.addListener(dropFirstSend);
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  const tabId = sender.tab?.id;
  if (
    sender.id !== chrome.runtime.id ||
    !allowed.includes(sender.origin) ||
    sender.frameId !== 0 ||
    !sender.documentId ||
    !Number.isInteger(tabId)
  )
    return;
  const previous = firstSends.get(tabId);
  const path = new URL(sender.url).pathname;
  switch (message.op) {
    case "firstSend": {
      if (
        !Array.isArray(message.entries) ||
        !message.entries.length ||
        message.entries.length > 100 ||
        !Number.isFinite(message.expiry)
      )
        return;
      const deadline = Math.min(message.expiry, Date.now() + 20000);
      if (deadline <= Date.now()) return;
      dropFirstSend(tabId);
      firstSends.set(tabId, {
        origin: sender.origin,
        documentId: sender.documentId,
        entries: message.entries,
        expiry: message.expiry,
        deadline,
        timer: setTimeout(() => dropFirstSend(tabId), deadline - Date.now()),
      });
      return reply(true);
    }
    case "bindFirstSend":
      if (
        previous?.documentId === sender.documentId &&
        previous.origin === sender.origin &&
        !previous.target
      )
        previous.target = message.target;
      return reply(true);
    case "cancelFirstSend":
      if (previous?.documentId === sender.documentId) dropFirstSend(tabId);
      return reply(true);
    case "takeFirstSend":
      if (!previous || previous.documentId === sender.documentId)
        return reply(null);
      if (previous.origin !== sender.origin) return;
      dropFirstSend(tabId);
      const routes = {
        "https://chatgpt.com":
          /\/(?:u?c\/[\w-]+|c\/local-chatgpt(?:%3A|:)[\w-]+)\/?$/i,
        "https://chat.deepseek.com": /^\/a\/chat\/s\/[\w-]+\/?$/,
        "https://claude.ai": /^\/chat\/[\w-]+\/?$/,
        "https://gemini.google.com": /^\/app\/[\w-]+\/?$/,
      };
      const destination = path.replace(/\/+$/, "");
      if (
        previous.target &&
        previous.target !== destination &&
        !(
          sender.origin === "https://chatgpt.com" &&
          destination.endsWith(previous.target)
        )
      )
        return reply(null);
      if (!routes[sender.origin]?.test(path) || Date.now() >= previous.deadline)
        return reply(null);
      return reply({ entries: previous.entries, expiry: previous.expiry });
  }
});
