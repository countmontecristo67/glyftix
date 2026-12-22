const $ = (s) => document.querySelector(s);
const field = $("#file"),
  connect = $("#connect"),
  feedback = $("#feedback");
let config;
async function status() {
  const info = await chrome.runtime
    .sendMessage({ op: "status" })
    .catch(() => null);
  $("#current").textContent = !info?.device
    ? "Нет данных о подключении"
    : info.logging === false
      ? "Web работает автономно, без журнала."
      : info.device === "local"
        ? "Сейчас журнал хранится локально"
        : (info.direct ? "Прямое подключение · " : "Через сотрудника · ") +
          info.device;
}
field.onchange = async () => {
  const file = field.files[0];
  config = null;
  connect.disabled = true;
  feedback.textContent = $("#preview").textContent = "";
  if (!file) return;
  try {
    if (file.size > 8192) throw Error();
    const data = JSON.parse(await file.text());
    if (file !== field.files[0]) return;
    if (
      !/^[a-f0-9]{16}$/.test(data.device) ||
      !data.public ||
      !data.token ||
      !data.url
    )
      throw Error();
    const url = new URL(data.url);
    if (
      url.username ||
      url.password ||
      url.search ||
      url.hash ||
      !(
        url.protocol === "https:" ||
        (url.protocol === "http:" && url.hostname === "127.0.0.1")
      )
    )
      throw Error();
    $("#preview").textContent =
      "Сервер · " + url.origin + " · Устройство · " + data.device;
    config = data;
    connect.disabled = false;
  } catch {
    feedback.textContent = "Выберите корректный файл .device.json.";
  }
};
connect.onclick = async () => {
  if (!config) return;
  field.disabled = connect.disabled = true;
  feedback.textContent = "Проверяю доступ и подпись политики…";
  try {
    const r = await chrome.runtime.sendMessage({
      op: "connect-device",
      config,
    });
    if (!r?.ok) {
      feedback.textContent =
        r?.error || "Обновите расширение и проверьте локальный обработчик.";
      return;
    }
    config = null;
    field.value = "";
    $("#preview").textContent = "";
    feedback.textContent =
      "Подключено. Обновите вкладку чата. Клиент «Сотрудник» для браузера больше не нужен.";
    await status();
  } catch {
    feedback.textContent = "Нет связи с локальным обработчиком.";
  } finally {
    field.disabled = false;
    connect.disabled = !config;
  }
};
status();
