const $ = (s) => document.querySelector(s),
  field = $("#draft");
let vaultTab, vaultSession;
let ticket = 0;
const portrait = $("#face");
const showFace = globalThis.glyftixMascot?.(portrait, null, portrait);
function face(name) {
  showFace?.(
    {
      wave: "idle",
      code: "typing",
      think: "offline",
      redact: "mask",
      approve: "safe",
      send: "safe",
    }[name] ?? name,
  );
}
function clear(typing = false) {
  ticket++;
  $("article").hidden = true;
  $("article pre").textContent = "";
  $("#copy").textContent = "Скопировать результат";
  face(typing && field.value ? "code" : "wave");
}
function show(message, detail, safe) {
  $("article").hidden = false;
  $("b").textContent = message;
  $("article p").textContent = detail;
  $("article pre").textContent = safe ?? "";
  $("article pre").hidden = $("#copy").hidden = !safe;
}
field.addEventListener("input", () => {
  clear(true);
});
$("#clear").onclick = () => {
  clear();
  field.value = "";
  field.focus();
};
$("#sample").onclick = () => {
  clear();
  field.value = "Отправь документ на demo@example.org по номеру заказа 12345.";
  face("code");
};
async function request(op) {
  const t = ++ticket;
  if (op === "scan") face("scan");
  let r;
  try {
    r = await chrome.runtime.sendMessage({
      op,
      text: op === "scan" ? field.value : undefined,
      reversible: op === "scan" && !!vaultSession,
    });
  } catch {}
  if (ticket !== t) return;
  if (!r || r.error) {
    $("#connection").textContent = "Нет проверки";
    face("think");
    show("Проверка недоступна", r?.error || "Проверьте установку glyftix Web.");
    return;
  }
  $("#connection").textContent = r.version ? "Personal" : "Web";
  $("#connection").title = r.profile;
  if (op === "status") {
    $("#route").textContent = !r.device
      ? "Обновите локальный обработчик glyftix."
      : r.logging === false
        ? "Автономно · журнал отключён"
        : r.device === "local"
          ? "Журнал на этом ПК · без привязки к сотруднику"
          : (r.direct
              ? "Прямое подключение · "
              : "Журнал через сотрудника · ") + r.device;
    if (r.collectValues)
      $("#route").textContent +=
        " · Администратору доступны исходные значения замен";
    return;
  }
  const block = r.action === "BLOCK";
  let detail = "";
  if (!block && vaultSession && r.count) {
    const reply = await vaultMessage("draftMask", {
      text: field.value,
      result: r,
    });
    if (ticket !== t) return;
    if (reply?.masked) {
      r.masked = reply.masked;
      detail = " · Обратимые метки";
    } else detail = " · Обычная замена без восстановления";
  }
  face(block ? "block" : r.count ? "redact" : "approve");
  show(
    block
      ? "Политика запрещает отправку"
      : r.count
        ? "Предпросмотр замены"
        : "Совпадений нет",
    (Number.isInteger(r.score) ? "Риск " + r.score + "/100 · " : "") +
      r.names.join(" · ") +
      detail || "Проверьте результат перед вставкой.",
    block ? null : (r.masked ?? field.value),
  );
}
$("#run").onclick = () => {
  clear();
  if (field.value.trim()) request("scan");
  else field.focus();
};
$("#copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("article pre").textContent);
    face("send");
    $("#copy").textContent = "Скопировано";
  } catch {
    $("#copy").textContent = "Выделите результат и скопируйте вручную";
  }
};
$("#documents").onclick = async () => {
  const [active] = await chrome.tabs.query({
    active: true,
    currentWindow: true,
  });
  await chrome.tabs.create({
    url: chrome.runtime.getURL("documents.html"),
    openerTabId: active?.id,
  });
};
$("#device-settings").onclick = () =>
  chrome.tabs.create({ url: chrome.runtime.getURL("device.html") });
request("status");

const statusLine = $("#tab-status"),
  reconnect = $("#reconnect");
const manifest = chrome.runtime.getManifest();
const supported = new Set(
  manifest.content_scripts[0].matches.map((pattern) => new URL(pattern).origin),
);
async function ping(tabId) {
  const info = await chrome.tabs.sendMessage(
    tabId,
    { op: "editorStatus" },
    { frameId: 0 },
  );
  if (!info || typeof info.detected !== "boolean")
    throw new Error("Пустой ответ скрипта");
  return info;
}
function explain(error) {
  const details = String(error.message || error)
    .replace(/(?:https?|chrome(?:-extension)?):\/\/[^\s"']+/g, "[адрес]")
    .slice(0, 170);
  if (details.includes("Receiving end does not exist"))
    return "На вкладке нет активного скрипта glyftix.";
  if (details.includes("Cannot access"))
    return "Chrome не дал запустить скрипт на этой странице.";
  return details;
}
async function tabStatus(retry = false) {
  statusLine.classList.remove("ready");
  reconnect.hidden = true;
  statusLine.textContent = "Проверяю подключение…";
  let tab;
  try {
    [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id) throw Error("Не удалось определить активную вкладку.");
    if (!tab.url) {
      statusLine.textContent =
        "Адрес вкладки недоступен. Откройте расширение на странице чата и проверьте доступ к этому сайту.";
      return;
    }
    const { origin, hostname } = new URL(tab.url);
    if (!supported.has(origin)) {
      statusLine.textContent =
        "Откройте glyftix во вкладке поддерживаемого чата.";
      return;
    }
    if (retry)
      await chrome.scripting.executeScript({
        target: { tabId: tab.id, frameIds: [0] },
        files: [
          "vault.js",
          "inline.js",
          "uploads.js",
          "mascot.js",
          "content.js",
        ],
      });
    const info = await ping(tab.id);
    if (info.version !== manifest.version) {
      statusLine.textContent =
        "На вкладке предыдущая версия. Обновите страницу чата.";
      return;
    }
    vaultTab = tab.id;
    vaultState(info.vault);
    statusLine.textContent =
      hostname +
      " · " +
      (info.detected
        ? "Поле чата найдено"
        : "Скрипт работает, но поле чата пока не найдено.");
    statusLine.classList.toggle("ready", info.detected);
    reconnect.hidden = info.detected;
  } catch (error) {
    statusLine.textContent =
      (retry ? "Ошибка подключения. " : "") + explain(error);
    reconnect.hidden = !tab?.id;
  }
}
reconnect.onclick = () => tabStatus(true);
tabStatus();

let answerRevision = 0;
function hideAnswer() {
  answerRevision++;
  const manual = !!$("#answer").value.trim();
  $("#clear-answer").hidden = !manual;
  $("#restore").textContent = manual
    ? "Восстановить вставленный текст"
    : "Восстановить последний ответ";
  $("#restored").hidden = $("#copy-restored").hidden = true;
  $("#restored").textContent = $("#restore-status").textContent = "";
}
function showRecovery(info) {
  const panel = $("#recovery");
  panel.hidden = false;
  const empty = !info.count && !info.pending;
  $("#forget").hidden = empty;
  $("#empty").hidden = !empty;
  $("#empty").textContent =
    info.reason ||
    "В этой вкладке нет сохранённых замен. Отправьте новый текст с заменами и оставьте вкладку открытой.";
}
let transitionTimer;
function vaultState(info) {
  if (!info) return;
  clearTimeout(transitionTimer);
  if (vaultSession !== info.session) $("#answer").value = "";
  vaultSession = info.session;
  $("#waiting").hidden = !info.pending;
  showRecovery(info);
  const currentTab = vaultTab;
  async function refresh() {
    const next = await vaultMessage("vaultStatus");
    if (currentTab !== vaultTab || info.session !== vaultSession) return;
    if (!next) {
      hideAnswer();
      $("#recovery").hidden = true;
      statusLine.textContent = "Откройте glyftix снова для подключения к чату.";
      return;
    }
    if (next.session !== info.session || next.pending !== info.pending)
      return vaultState(next);
    showRecovery(next);
    transitionTimer = setTimeout(refresh, next.pending ? 600 : 2500);
  }
  transitionTimer = setTimeout(refresh, info.pending ? 600 : 2500);
  hideAnswer();
}
async function vaultMessage(op, extra = {}) {
  try {
    return await chrome.tabs.sendMessage(
      vaultTab,
      { op, session: vaultSession, ...extra },
      { frameId: 0 },
    );
  } catch {
    return null;
  }
}
async function changeVault(op) {
  const info = await vaultMessage(op);
  if (!info) {
    statusLine.textContent = "Обновите вкладку чата и откройте glyftix снова.";
    return;
  }
  clear();
  vaultState(info);
}
$("#forget").onclick = () => changeVault("clearVault");
$("#answer").oninput = hideAnswer;
async function restore(text) {
  hideAnswer();
  if (text === undefined && $("#answer").value.trim())
    text = $("#answer").value;
  if (text !== undefined && !text.trim()) {
    $("#restore-status").textContent = "Сначала вставьте ответ с метками.";
    return;
  }
  const revision = answerRevision;
  const r = await vaultMessage("restore", { text });
  if (revision !== answerRevision) return;
  if (!r?.restored) {
    $("#restore-status").textContent = r?.error || "Вкладка недоступна.";
    return;
  }
  $("#restore-status").textContent =
    "Восстановлено · " +
    r.count +
    (r.unknown ? " · Неизвестных меток " + r.unknown : "") +
    " · Только в glyftix";
  face("restore");
  $("#restored").textContent = r.restored;
  $("#restored").hidden = $("#copy-restored").hidden = false;
}
$("#restore").onclick = () => restore();
$("#clear-answer").onclick = () => {
  $("#answer").value = "";
  hideAnswer();
};
$("#copy-restored").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("#restored").textContent);
    $("#restore-status").textContent =
      "Исходные данные скопированы в буфер обмена.";
  } catch {
    $("#restore-status").textContent =
      "Выделите результат и скопируйте вручную.";
  }
};
