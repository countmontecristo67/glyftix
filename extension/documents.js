"use strict";
const $ = (id) => document.getElementById(id);
const local = globalThis.glyftixVault;
const face = globalThis.glyftixMascot?.($("face"), null, $("face"));
let tab,
  session,
  revision = 0,
  responseRevision = 0;
const formats = ".txt,.csv,.tsv,.docx,.xlsx,.pdf,.png,.jpg,.jpeg,.webp";
function note(id, text, error = false) {
  $(id).textContent = text;
  $(id).classList.toggle("error", error);
}
async function vault(op, extra = {}) {
  if (tab != null) {
    const res = await chrome.tabs.sendMessage(
      tab,
      { op, session, ...extra },
      { frameId: 0 },
    );
    if (!res) throw Error();
    return res;
  }
  if (op === "draftMask")
    return { masked: local.mask(session, extra.text, extra.result) };
  if (op === "restore") return local.restore(session, extra.text);
  if (op === "clearVault" && session === local.state().session) local.clear();
  return local.state();
}
function resetSource() {
  revision++;
  $("clean").value = "";
  $("review").checked = false;
  $("preview").hidden = true;
  $("review").onchange();
}
function resetAnswer() {
  responseRevision++;
  $("original").value = "";
  $("result").hidden = true;
}
function reset() {
  face?.("idle");
  resetSource();
  resetAnswer();
  for (const id of ["paste", "source", "answer"]) $(id).value = "";
  note("status", "");
  note("restoreStatus", "");
}
function enable(value) {
  for (const id of ["source", "answer", "paste", "forget"])
    $(id).disabled = !value;
}
async function init() {
  enable(false);
  try {
    const info = await chrome.runtime.sendMessage({ op: "status" });
    if (typeof info?.logging !== "boolean") throw Error();
    $("mode").textContent = info.logging
      ? info.collectValues
        ? "Personal · администратору доступны исходные значения замен"
        : "Personal · события документов в журнале"
      : "Автономно · без журнала";
    const current = await chrome.tabs.getCurrent();
    if (current?.openerTabId != null) {
      const opener = await chrome.tabs.get(current.openerTabId);
      if (
        opener.url &&
        chrome.runtime
          .getManifest()
          .host_permissions.some(
            (p) => new URL(p).origin === new URL(opener.url).origin,
          )
      ) {
        tab = opener.id;
        $("session").textContent =
          "Связано с чатом · " + new URL(opener.url).hostname;
      }
    }
    if (tab == null)
      $("session").textContent =
        "Метки действуют в этой вкладке. Для связи с чатом откройте документы из расширения на странице чата.";
    session = (await vault("vaultStatus")).session;
    if (!session) throw Error();
    enable(true);
  } catch {
    note(
      "session",
      "Не удалось подключиться. Обновите Web и вкладку чата, затем откройте документы заново.",
      true,
    );
  }
}
async function native(payload) {
  const res = await chrome.runtime.sendNativeMessage(
    "org.glyftix.personal",
    payload,
  );
  if (!res || res.error)
    throw new Error(res?.error || "Нет ответа от локального обработчика.");
  return res;
}
async function read(file) {
  if (!file.size || file.size > 4194304)
    throw Error("Нужен непустой файл до 4 МБ.");
  const encoded = await new Promise((ok, fail) => {
    const reader = new FileReader();
    reader.onload = () => ok(reader.result.split(",")[1]);
    reader.onerror = () => fail(Error("Файл недоступен."));
    reader.readAsDataURL(file);
  });
  return native({
    op: "extract",
    kind: file.name.split(".").pop().toLowerCase(),
    encoded,
  });
}
function detail(e) {
  return e.message?.match(/[А-Яа-я]/)
    ? e.message
    : "Обработка недоступна. Проверьте локальный обработчик и вкладку чата.";
}
async function mask(file) {
  resetSource();
  const id = revision;
  face?.(/\.(png|jpe?g|webp)$/i.test(file.name) ? "vision" : "document");
  note("status", "Распознаю и проверяю текст…");
  try {
    const { text, ocr } = await read(file);
    if (id !== revision) return;
    const r = await chrome.runtime.sendMessage({
      op: "scan",
      text,
      reversible: true,
    });
    if (id !== revision) return;
    if (!r || r.error) throw Error(r?.error);
    if (r.action === "BLOCK")
      throw Error("Выдача копии запрещена политикой. " + r.names.join(" · "));
    let clean = text,
      summary = "Совпадений нет. Проверьте текст вручную.";
    if (r.count) {
      const result = r.ranges?.length
        ? await vault("draftMask", { text, result: r })
        : null;
      if (id !== revision) return;
      clean = result?.masked || r.masked;
      if (!clean) throw Error("Копия недоступна.");
      summary =
        "Совпадений — " +
        r.count +
        ". " +
        (result?.masked
          ? "Замены обратимы."
          : "Обычные маски. Восстановление невозможно.");
    }
    const aliases = clean.match(/\[[A-Z_]+_\d{1,3}_[a-z]{12}\]/g) || [];
    const check = await chrome.runtime.sendMessage({
      op: "scan",
      text: clean,
      aliases: [...new Set(aliases)].filter((key) => !text.includes(key)),
      verify: true,
    });
    if (id !== revision) return;
    if (check?.action !== "ALLOW" || check.count !== 0)
      throw Error("Повторная проверка не пройдена. Копия не выдана.");
    if (r.event) {
      const audit = await chrome.runtime
        .sendMessage({ op: "incident", event: r.event, flag: "masked" })
        .catch(() => null);
      if (id !== revision) return;
      if (!audit?.ok) r.auditError = true;
    }
    note(
      "status",
      (ocr ? "OCR может ошибаться в цифрах и буквах. " : "") +
        summary +
        (r.auditError ? " Не удалось записать событие." : ""),
    );
    face?.(r.count ? "mask" : "safe");
    $("clean").value = clean;
    $("preview").hidden = false;
  } catch (e) {
    if (id === revision) {
      face?.(/запрещена|не пройдена/.test(e.message) ? "block" : "offline");
      note("status", detail(e), true);
    }
  }
}
async function restore(file) {
  resetAnswer();
  const id = responseRevision;
  if (!file && !$("paste").value.trim()) return note("restoreStatus", "");
  note("restoreStatus", "Проверяю метки…");
  try {
    const text = file ? (await read(file)).text : $("paste").value;
    if (id !== responseRevision) return;
    const r = await vault("restore", { text });
    if (id !== responseRevision) return;
    if (!r.restored) throw Error(r.error);
    note(
      "restoreStatus",
      "Восстановлено — " +
        r.count +
        "." +
        (r.unknown
          ? " Неизвестные метки оставлены без изменений — " + r.unknown + "."
          : ""),
      !!r.unknown,
    );
    face?.("restore");
    $("original").value = r.restored;
    $("result").hidden = false;
  } catch (e) {
    if (id === responseRevision) note("restoreStatus", detail(e), true);
  }
}
async function save(original, format) {
  const text = $(original ? "original" : "clean").value;
  if (!text || (!original && !$("review").checked)) return;
  const id = original ? responseRevision : revision;
  const status = original ? "restoreStatus" : "status";
  try {
    if (format === "copy") {
      await navigator.clipboard.writeText(text);
      note(
        status,
        original
          ? "Исходные данные скопированы в буфер."
          : "Копия в буфере обмена.",
      );
      return;
    }
    let bytes = text;
    if (format === "docx") {
      const r = await native({ op: "export-docx", text });
      bytes = Uint8Array.from(atob(r.encoded), (c) => c.charCodeAt(0));
    }
    if (
      id !== (original ? responseRevision : revision) ||
      (!original && !$("review").checked)
    )
      return;
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
      new Blob([bytes], {
        type:
          format === "txt"
            ? "text/plain;charset=utf-8"
            : "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      }),
    );
    link.download = (original ? "glyftix-restored." : "glyftix-copy.") + format;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  } catch (e) {
    note(status, detail(e), true);
  }
}
for (const id of ["source", "answer"]) {
  $(id).accept = formats;
  $(id).onchange = () => {
    const file = $(id).files[0];
    $(id).value = "";
    if (!file) return;
    if (id === "source") mask(file);
    else {
      $("paste").value = "";
      restore(file);
    }
  };
}
$("paste").oninput = () => restore();
$("review").onchange = () => {
  for (const id of ["copy", "txt", "docx"])
    $(id).disabled = !$("review").checked;
};
for (const [id, f] of [
  ["copy", "copy"],
  ["txt", "txt"],
  ["docx", "docx"],
  ["copyOriginal", "copy"],
  ["originalTxt", "txt"],
  ["originalDocx", "docx"],
]) {
  $(id).onclick = () =>
    save(id.includes("Original") || id.startsWith("original"), f);
}
$("forget").onclick = async () => {
  if (!confirm("Стереть все соответствия этого сеанса, включая связанный чат?"))
    return;
  reset();
  try {
    session = (await vault("clearVault")).session;
    note("status", "Соответствия удалены.");
  } catch {
    enable(false);
    note("session", "Чат недоступен.", true);
  }
};
window.addEventListener("pagehide", reset);
setInterval(async () => {
  if (!session) return;
  try {
    if ((await vault("vaultStatus")).session === session) return;
  } catch {}
  session = null;
  reset();
  enable(false);
  note("session", "Сеанс завершён. Откройте документы заново.", true);
}, 2000);
init();
