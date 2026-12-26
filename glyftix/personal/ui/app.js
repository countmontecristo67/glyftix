"use strict";
const $ = (s) => document.querySelector(s),
  article = $("article"),
  modal = $("dialog");
const key = location.hash.slice(1) || sessionStorage.session;
if (key) sessionStorage.session = key;
history.replaceState(null, "", "/");
window.addEventListener("hashchange", () => {
  if (location.hash.length > 1) location.reload();
});
const paths = {
  chart: "M3 3v18h18M8 16v-5m5 5V5m5 11V8",
  shield: "M12 2 3 6v6q0 6 9 10 9-4 9-10V6z M8 12l3 3 5-6",
  user: "M12 3a4 4 0 1 0 .1 0 M4 21v-2q0-5 8-5t8 5v2",
  mail: "M2 5h20v14H2z M2 6l10 8L22 6",
  phone: "M6 2h12v20H6z M11 19h2",
  edit: "M3 21l5-1L22 6l-4-4L4 16z M15 5l4 4",
  add: "M5 12h14M12 5v14",
  close: "M6 6l12 12M6 18 18 6",
  search: "M10 3a7 7 0 1 0 .1 0M15 15l6 6",
  device: "M2 3h20v14H2z M12 17v4M7 21h10",
  file: "M5 2h10l4 4v16H5z M9 11h6M9 15h6",
  card: "M2 5h20v14H2z M2 10h20M6 15h3",
  test: "M9 2h6 M10 2v7L3 20q0 2 2 2h14q2 0 2-2L14 9V2M7 14h10",
  send: "M3 11 22 2 14 22l-3-9zM11 13 22 2",
  profile: "M3 6h4m4 0h10M3 18h10m4 0h4M7 4h4v4H7zM13 16h4v4h-4z",
  code: "M7 6l-6 6 6 6M17 6l6 6-6 6M14 3l-4 18",
};
const icon = (n) =>
  '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' +
  paths[n] +
  '"/></svg>';
const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const risks = {
  LOW: "Низкий",
  MEDIUM: "Средний",
  HIGH: "Высокий",
  CRITICAL: "Критический",
  NONE: "Нет риска",
};
const actions = {
  INFORM: "Сообщить",
  WARN: "Предупредить (в чате автозамена)",
  MASK: "Скрыть данные",
  BLOCK: "Заблокировать",
  ALLOW: "Разрешить",
};
const types = {
  builtin: "Встроенное",
  fingerprint: "Отпечаток документа",
  dictionary: "Словарь",
  regex: "Шаблон",
  all: "Сочетание",
};
const pages = {
  overview: ["chart", "Обзор"],
  rules: ["shield", "Правила"],
  test: ["test", "Проверка"],
  incidents: ["file", "Инциденты"],
  devices: ["device", "Устройства"],
  access: ["user", "Доступ"],
  profile: ["profile", "Профиль"],
};
let state,
  draft,
  page = "overview",
  filter = "any",
  query = "",
  timer,
  sample = "",
  agent = false,
  limited = false;
const dirty = () => JSON.stringify(draft) !== JSON.stringify(state.policy);
const button = (id, label, pic = "", cls = "") =>
  '<button type="button" class="' +
  cls +
  '" data-do="' +
  id +
  '">' +
  (pic ? icon(pic) : "") +
  label +
  "</button>";
const pill = (text, cls = "") =>
  '<span class="pill ' + cls + '">' + esc(text) + "</span>";
const options = (o, v) =>
  Object.entries(o)
    .map(
      ([k, t]) =>
        '<option value="' +
        k +
        '" ' +
        (k === v ? "selected" : "") +
        ">" +
        esc(t) +
        "</option>",
    )
    .join("");
const heading = (title, desc, extra = "") =>
  '<div class="heading"><div><h1>' +
  title +
  "</h1><p>" +
  desc +
  "</p></div>" +
  extra +
  "</div>";
function notify(msg) {
  if (modal.open) {
    $("#error").textContent = msg;
    return;
  }
  const el = $("#notice");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => (el.hidden = true), 5000);
}
async function api(route, body = {}) {
  const res = await fetch("/" + route, {
    method: "POST",
    headers: {
      Authorization: "Bearer " + key,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (res.status === 403 && limited && ["incidents", "state"].includes(route)) {
    sessionStorage.removeItem("session");
    document.querySelectorAll("dialog[open]").forEach((d) => d.close());
    document.body.textContent =
      "Доступ завершён. Запросите новую ссылку у администратора.";
  }
  if (!res.ok) throw Error(data.error || "Ошибка запроса");
  return data;
}
function download(name, data) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
function popup(title, body, save, submit, extra = "") {
  modal.innerHTML =
    '<div class="heading"><h2>' +
    esc(title) +
    "</h2>" +
    button("close", "", "close", "plain") +
    '</div><form class="stack">' +
    body +
    '<div id="error" role="alert"></div><div class="row">' +
    extra +
    button("close", "Отмена") +
    '<button class="primary">' +
    save +
    "</button></div></form>";
  modal.querySelector('[data-do="close"]').ariaLabel = "Закрыть";
  modal.showModal();
  modal.querySelector("form").onsubmit = async (e) => {
    e.preventDefault();
    const b = e.submitter;
    if (b) b.disabled = true;
    try {
      await submit();
      modal.close();
      render();
    } catch (err) {
      notify(err.message);
    } finally {
      if (b) b.disabled = false;
    }
  };
}
function header() {
  if (limited) {
    $("header").innerHTML =
      "<b>" + esc(state.name) + "</b>" + pill(roleNames[state.role], "LOW");
    return;
  }
  $("header").innerHTML = agent
    ? "<b>" +
      esc(state.name || "Устройство") +
      '</b><div class="row">' +
      pill(
        state.online
          ? "Синхронизировано"
          : state.denied
            ? "Доступ отклонён"
            : state.version
              ? "Из кеша"
              : "Нет связи",
        state.online ? "ok" : "MEDIUM",
      ) +
      button("refresh", "Обновить") +
      "</div>"
    : "<div><b>" +
      esc(draft.name) +
      '</b></div><div class="row">' +
      (dirty()
        ? pill("Черновик", "MEDIUM") + button("undo", "Отменить")
        : pill("Опубликовано", "ok")) +
      button("publish", "Опубликовать", "send", "primary") +
      "</div>";
  if (!agent) $('[data-do="publish"]').disabled = !dirty();
}
function render() {
  header();
  $("nav").innerHTML = agent
    ? '<small>Рабочее место</small><button class="active">' +
      icon("test") +
      "Проверка</button>"
    : "<small>Управление</small>" +
      Object.entries(pages)
        .filter(([id]) => !limited || id === "incidents" || id === "overview")
        .map(([k, [pic, name]]) =>
          button(k, name, pic, k === page ? "active" : ""),
        )
        .join("");
  $("#tip").innerHTML =
    '<div><img src="/mascot.png" alt=""><h3>' +
    (agent ? "Локальный анализ" : "Проверьте правила") +
    "</h3><p>" +
    (agent
      ? "Текст остаётся на этом компьютере."
      : "Посмотрите результат на примере до публикации.") +
    "</p>" +
    (agent ? "" : button("test", "К проверке →")) +
    "</div>";
  $("#role").innerHTML =
    "<i>" +
    icon("user") +
    "</i><div><b>" +
    (agent ? "Сотрудник" : "Администратор") +
    "</b><br><small>glyftix · 0.24.0</small></div>";
  if (limited) {
    $("#tip").textContent =
      state.role === "observer"
        ? "Доступ только для чтения"
        : "Просмотр исходных значений регистрируется";
    $("#role").textContent = roleNames[state.role];
  }
  if (page === "overview") dashboard();
  if (page === "access") accessPage();
  if (page === "rules") rules();
  if (page === "test") test();
  if (page === "devices") devices();
  if (page === "incidents") incidents();
  if (page === "profile") profile();
}
function rules() {
  article.innerHTML =
    heading(
      "Правила защиты",
      "Выберите, какие данные искать и что делать при совпадении.",
      button("new", "Добавить правило", "add", "primary"),
    ) +
    '<div class="card"><div class="tool"><div class="tabs"></div><label class="search">' +
    icon("search") +
    '<input type="search" aria-label="Поиск правил" placeholder="Найти правило" value="' +
    esc(query) +
    '"></label></div><div class="table"><table><thead><tr><th>Правило</th><th>Риск</th><th>Действие</th><th>Вкл.</th><th></th></tr></thead><tbody></tbody></table></div></div><p>«Заблокировать» скрывает результат в клиенте glyftix. Другие приложения не контролируются.</p>';
  $(".search input").oninput = (e) => {
    query = e.target.value;
    rows();
  };
  rows();
}
function toggle(k, on, name) {
  return (
    '<button class="switch" role="switch" aria-label="' +
    esc(name) +
    '" aria-checked="' +
    on +
    '" data-switch="' +
    k +
    '"></button>'
  );
}
function rows() {
  const filters = {
    any: "Все",
    enabled: "Активные",
    custom: "Свои",
    all: "Сочетания",
  };
  const filtered = (f) =>
    draft.rules.filter(
      (r) =>
        ({
          any: true,
          enabled: r.enabled,
          custom: r.id.startsWith("USR_"),
          all: r.type === "all",
        })[f],
    );
  $(".tabs").innerHTML = Object.entries(filters)
    .map(([k, t]) =>
      button(
        "filter-" + k,
        t + " " + filtered(k).length,
        "",
        filter === k ? "active" : "",
      ),
    )
    .join("");
  $("tbody").innerHTML =
    filtered(filter)
      .filter((r) =>
        (r.name + " " + r.id).toLowerCase().includes(query.toLowerCase()),
      )
      .map((r) => {
        let pic =
          {
            EMAIL: "mail",
            PHONE: "phone",
            PERSON: "user",
            BANK_CARD: "card",
            CREDENTIAL: "shield",
          }[r.id] ||
          { regex: "code", all: "profile" }[r.type] ||
          "file";
        return (
          '<tr data-edit="' +
          r.id +
          '" class="' +
          (r.enabled ? "" : "disabled") +
          '"><td><div class="row"><i class="icon">' +
          icon(pic) +
          "</i><div><b>" +
          esc(r.name) +
          "</b><small>" +
          types[r.type] +
          (!draft.ner && ["LOCATION", "ORGANIZATION"].includes(r.id)
            ? " · Включите NER в профиле"
            : "") +
          (!draft.context && state.contextRules?.some((x) => x.id === r.id)
            ? " · Включите контекстный анализ в профиле"
            : "") +
          (r.exceptions.length ? " · Исключения: " + r.exceptions.length : "") +
          "</small></div></div></td><td>" +
          pill(risks[r.risk], r.risk) +
          "</td><td>" +
          actions[r.action] +
          "</td><td>" +
          toggle(r.id, r.enabled, r.name) +
          '</td><td><button class="plain" aria-label="Изменить ' +
          esc(r.name) +
          '">' +
          icon("edit") +
          "</button></td></tr>"
        );
      })
      .join("") ||
    '<tr><td class="empty" colspan="5">Нет подходящих правил</td></tr>';
}
async function fingerprintValue(rule) {
  const file = $("#reference").files[0];
  if (!file && rule.type === "fingerprint") return rule.value;
  if (!file || file.size > 4194304) throw Error("Выберите документ до 4 МБ");
  const data = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.onerror = () => reject(Error("Ошибка чтения документа"));
    reader.readAsDataURL(file);
  });
  return api("fingerprint", {
    kind: file.name.split(".").pop().toLowerCase(),
    file: data,
  });
}
function edit(id) {
  const old = draft.rules.find((r) => r.id === id);
  const r = old || {
    id: "USR_" + crypto.randomUUID().replaceAll("-", "").toUpperCase(),
    name: "",
    type: "dictionary",
    value: "",
    enabled: true,
    risk: "HIGH",
    action: "MASK",
    exceptions: [],
  };
  const fixed = r.type === "builtin";
  popup(
    old ? "Настроить правило" : "Новое правило",
    '<label>Название<input id="name" required maxlength="80" value="' +
      esc(r.name) +
      '" placeholder="Например, проекты отдела"></label>' +
      (fixed
        ? ""
        : '<label>Как искать<select id="type">' +
          options(
            {
              fingerprint: "Отпечаток документа",
              dictionary: "Словарь фраз",
              regex: "Регулярное выражение",
              all: "Все выбранные категории вместе",
            },
            r.type,
          ) +
          "</select></label>") +
      '<div id="detail"></div><div class="two"><label>Риск<select id="risk">' +
      options(Object.fromEntries(Object.entries(risks).slice(0, 4)), r.risk) +
      '</select></label><label>Действие<select id="action">' +
      options(
        Object.fromEntries(Object.entries(actions).slice(0, 4)),
        r.action,
      ) +
      '</select></label></div><small>При нескольких совпадениях применяется самое строгое действие. Маскирование скрывает все находки.</small><label id="ex">Исключения<textarea placeholder="Каждое значение с новой строки">' +
      esc(r.exceptions.join("\n")) +
      "</textarea><small>Точное совпадение с учётом регистра, только в этом правиле.</small></label>",
    "Сохранить в черновик",
    async () => {
      const type = fixed ? "builtin" : $("#type").value;
      const value =
        type === "fingerprint"
          ? await fingerprintValue(r)
          : fixed
            ? ""
            : type === "all"
              ? Array.from(
                  modal.querySelectorAll("input:checked"),
                  (e) => e.value,
                )
              : $("#value").value;
      const next = {
        ...r,
        name: $("#name").value.trim(),
        type,
        value,
        risk: $("#risk").value,
        action: $("#action").value,
        exceptions: ["all", "fingerprint"].includes(type)
          ? []
          : $("#ex textarea").value.split("\n").filter(Boolean),
      };
      const updated = structuredClone(draft);
      if (old)
        updated.rules[updated.rules.findIndex((x) => x.id === id)] = next;
      else updated.rules.unshift(next);
      await api("validate", { policy: updated });
      draft = updated;
      filter = "any";
      query = "";
    },
    old && !fixed ? button("delete", "Удалить", "", "danger") : "",
  );
  const details = () => {
    const t = fixed ? "builtin" : $("#type").value;
    if (t === "fingerprint") {
      $("#ex").style.display = "none";
      if (r.type !== t) {
        $("#risk").value = "CRITICAL";
        $("#action").value = "BLOCK";
      }
      $("#detail").innerHTML =
        '<label>Эталонный документ<input type="file" id="reference" accept=".txt,.csv,.tsv,.docx,.xlsx,.pdf" ' +
        (r.type === t ? "" : "required") +
        "></label><small>" +
        (r.type === t
          ? "Сохранено фрагментов · " +
            r.value.hashes.length +
            ". Выберите файл для замены. "
          : "") +
        "Совпадение от 8 слов подряд. До 4 МБ и 12 000 символов. Файл обрабатывается локально. В профиль попадут название правила и отпечатки.</small>";
      return;
    }
    $("#ex").style.display = t === "all" ? "none" : "grid";
    $("#detail").innerHTML = fixed
      ? "<small>Формат распознаётся встроенным детектором. Измените риск, действие и точечные исключения ниже.</small>"
      : t === "all"
        ? "<small>Выберите минимум два правила. Все они должны сработать в одном сообщении.</small>" +
          draft.rules
            .filter((a) => a.type !== "all" && a.id !== id)
            .map(
              (a) =>
                '<label class="check"><input type="checkbox" value="' +
                a.id +
                '" ' +
                (r.type === "all" && r.value.includes(a.id) ? "checked" : "") +
                ">" +
                esc(a.name) +
                (a.enabled ? "" : " (выкл.)") +
                "</label>",
            )
            .join("")
        : "<label>" +
          (t === "dictionary" ? "Фразы по одной на строку" : "Шаблон RE2") +
          '<textarea id="value" required placeholder="' +
          (t === "dictionary" ? "Северный маяк" : "DOC-[0-9]{6}") +
          '">' +
          (r.type === t ? esc(r.value) : "") +
          "</textarea><small>" +
          (t === "dictionary"
            ? "Учитываем склонения, транслит и похожие буквы."
            : "Проверяется исходный текст с учётом регистра.") +
          "</small></label>";
  };
  details();
  if (!fixed) $("#type").onchange = details;
  if (old && !fixed)
    $('[data-do="delete"]').onclick = async () => {
      try {
        const p = { ...draft, rules: draft.rules.filter((a) => a.id !== id) };
        await api("validate", { policy: p });
        draft = p;
        modal.close();
        render();
      } catch (e) {
        notify(e.message);
      }
    };
}
function browserLink() {
  const target = $("#browser-link");
  if (!agent || !target) return;
  if (!state.device) {
    target.textContent =
      "Для отображения привязки браузера перезапустите клиент «Сотрудник».";
    return;
  }
  if (state.denied) {
    target.innerHTML =
      '<div class="card pad"><h3 class="danger">Сервер отклонил доступ устройства</h3><p>Логи не передаются. Проверьте устройство в админ-панели. Если доступ отозван, запустите клиент с новым файлом .device.json и заново привяжите браузер.</p></div>';
    return;
  }
  target.innerHTML =
    '<div class="card pad row between wrap"><div><h3>Веб-расширение · Chrome и Chromium</h3><p>' +
    (state.browserLinked
      ? "Привязано к этому устройству. Оставьте клиент запущенным для передачи событий."
      : "Применить профиль сотрудника к расширению и передавать события в «Инциденты».") +
    "</p><small>Устройство · " +
    esc(state.device) +
    "</small></div>" +
    (state.browserLinked
      ? pill("Привязано", "ok")
      : button("link-browser", "Подключить расширение", "device", "primary")) +
    "</div>";
}
function test() {
  article.innerHTML =
    heading(
      "Проверка текста",
      agent
        ? "Вставьте сообщение перед отправкой в ИИ. Проверка выполняется на вашем компьютере."
        : "Проверка использует текущий черновик. Сотрудники получат изменения после публикации.",
    ) +
    (agent ? '<div id="browser-link"></div>' : "") +
    '<div class="card pad stack"><div class="row between"><b>Текст сообщения</b>' +
    button("example", "Вставить пример") +
    '</div><textarea maxlength="12000" id="sample" placeholder="Напишите или вставьте текст…">' +
    esc(sample) +
    '</textarea><div class="row">' +
    button("run", "Проверить", "shield", "primary") +
    button("reset", "Очистить") +
    '</div></div><div class="card pad" id="output"></div><p>Проверьте результат вручную. glyftix не перехватывает отправку из других приложений.</p>';
  browserLink();
  $("#sample").oninput = (e) => {
    sample = e.target.value;
    $("#output").innerHTML = "";
  };
}
function devices() {
  article.innerHTML =
    heading(
      "Устройства",
      "Компьютеры запрашивают опубликованную политику каждые 30 секунд.",
      button("register", "Подключить", "add", "primary"),
    ) +
    '<div class="card pad stack">' +
    (state.devices.length
      ? state.devices
          .map(
            (d) =>
              '<div class="row between wrap"><div><b>' +
              esc(d.name) +
              "</b><br><small>" +
              esc(d.id) +
              " · В расширении нажмите «Выбрать .device.json»</small><p>" +
              (d.last
                ? "Запрос " + new Date(d.last * 1000).toLocaleString("ru-RU")
                : "Ожидает подключения") +
              "</p></div>" +
              pill(
                d.version ? "Версия " + d.version : "Нет версии",
                d.version === state.version ? "ok" : "MEDIUM",
              ) +
              button("revoke-" + d.id, "Отозвать", "", "danger") +
              "</div>",
          )
          .join("")
      : '<div class="empty"><img src="/mascot.png" alt=""><h2>Пока нет устройств</h2><p>Нажмите «Подключить», чтобы выпустить персональный файл доступа.</p></div>') +
    '</div><div class="card pad stack"><h3>Сервер синхронизации</h3><pre>' +
    esc(state.url) +
    "</pre><p>" +
    (state.url.startsWith("http:")
      ? "Локальный режим для проверки на этом ПК. Для других ПК укажите внешний адрес HTTPS при запуске сервера."
      : "Убедитесь, что адрес доступен с рабочих компьютеров.") +
    "</p><div>" +
    button("reload", "Обновить статусы") +
    "</div></div>";
}
function profile() {
  article.innerHTML =
    heading("Профиль", "Одна общая политика для подключённых устройств.") +
    '<div class="card pad stack"><label>Название политики<input id="policyName" maxlength="64" value="' +
    esc(draft.name) +
    '"></label><div class="row between"><div><b>Нейросетевое распознавание</b><p>Имена, организации и места в свободном тексте. Требуется установка модели на каждом ПК.</p></div>' +
    toggle("NER", draft.ner, "Нейросеть") +
    '</div><div class="row between"><div><b>Исходные значения для расследований</b><p>После подтверждённой замены Web передаст зашифрованные значения администратору. Хранение до 30 дней. Доступ по кнопке в инциденте. Обнаруженные секреты доступа и пользовательские правила исключены.</p></div>' +
    toggle("EVIDENCE", !!draft.evidenceKey, "Сохранять исходные значения") +
    '</div><div class="row between"><div><b>Контекстный анализ</b><p>Экспериментальная проверка финансов, переговоров, выплат, диагнозов и внутренних методик. Возможны ложные блокировки. Настройте категории в правилах.</p></div>' +
    toggle("CONTEXT_ON", !!draft.context, "Контекстный анализ") +
    (state.contextRules?.some((r) => !draft.rules.some((x) => x.id === r.id))
      ? button("extend-context", "Добавить новые правила")
      : "") +
    '</div><div class="row between"><div><b>glyftix Context Engine</b><p>Эксперимент. Ищет номера документов, карт и счетов по соседним словам и заголовкам. Возможны лишние совпадения. Действия задаются в правилах.</p></div>' +
    toggle("ENGINE_ON", !!draft.contextEngine, "glyftix Context Engine") +
    '</div><div class="row between"><div><b>Пороги риска</b><p>Баллы от 0 до 100 могут усилить действие правила. Повторы одной категории баллы не добавляют.</p></div>' +
    toggle("RISK_ON", !!draft.thresholds, "Пороги риска") +
    (draft.thresholds
      ? '</div><div class="two"><label>Скрыть от<input id="maskLimit" type="number" min="1" max="99" value="' +
        draft.thresholds[0] +
        '"></label><label>Блокировать от<input id="blockLimit" type="number" min="2" max="100" value="' +
        draft.thresholds[1] +
        '"></label>'
      : "") +
    '</div></div><div class="card pad stack"><h3>Обмен настройками</h3><p>JSON включает словари и исключения. Храните его как конфиденциальный файл. Импорт заменит черновик.</p><div class="row">' +
    button("export", "Скачать профиль") +
    button("import", "Импортировать") +
    '</div><input class="files" type="file" id="file" accept=".json"></div>';
  if (draft.thresholds)
    ["maskLimit", "blockLimit"].forEach((id, i) => {
      $("#" + id).oninput = (e) => {
        draft.thresholds[i] = Number(e.target.value);
        header();
      };
    });
  $("#policyName").oninput = (e) => {
    draft.name = e.target.value;
    header();
  };
  $("#file").onchange = async (e) => {
    try {
      const file = e.target.files[0];
      if (!file) return;
      if (file.size > 500000) throw Error("Файл слишком большой");
      const p = await api("validate", {
        policy: JSON.parse(await file.text()),
      });
      delete p.evidenceKey;
      draft = p;
      render();
      notify("Профиль загружен в черновик");
    } catch {
      notify("Проверьте формат профиля JSON");
    }
  };
}
async function loadDevices() {
  const s = await api("state");
  state.devices = s.devices;
  devices();
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("button"),
    op = b?.dataset.do,
    k = b?.dataset.switch;
  try {
    if (k) {
      if (k === "EVIDENCE") {
        if (draft.evidenceKey) delete draft.evidenceKey;
        else draft.evidenceKey = state.evidencePublic;
        render();
      } else if (k === "RISK_ON" || k === "CONTEXT_ON") {
        if (k === "RISK_ON")
          draft.thresholds = draft.thresholds ? null : [50, 90];
        else draft.context = !draft.context;
        render();
      } else if (k === "ENGINE_ON") {
        if (draft.contextEngine) delete draft.contextEngine;
        else draft.contextEngine = true;
        render();
      } else if (k === "NER") {
        draft.ner = !draft.ner;
        render();
      } else {
        const r = draft.rules.find((x) => x.id === k);
        r.enabled = !r.enabled;
        rows();
        header();
      }
      return;
    }
    const row = e.target.closest("tr[data-edit]");
    if (row) {
      edit(row.dataset.edit);
      return;
    }
    if (!op) return;
    if (op in pages) {
      page = op;
      render();
      if (op === "devices") await loadDevices();
      return;
    }
    if (op.startsWith("filter-")) {
      filter = op.slice(7);
      rows();
      return;
    }
    if (op === "extend-context") {
      const extra = state.contextRules.filter(
        (r) => !draft.rules.some((x) => x.id === r.id),
      );
      if (extra.length + draft.rules.length > 100)
        return notify("В профиле недостаточно места для новых правил");
      draft.rules.push(...structuredClone(extra));
      render();
      notify("Правила добавлены в черновик");
    }
    if (op === "new") edit();
    if (op === "close") modal.close();
    if (op === "undo" && confirm("Вернуться к опубликованным настройкам?")) {
      draft = structuredClone(state.policy);
      render();
    }
    if (op === "publish")
      popup(
        "Опубликовать изменения?",
        (draft.evidenceKey
          ? "<p><b>После публикации подключённые устройства будут передавать исходные значения замен для расследований.</b></p>"
          : "") +
          "<p>Версия " +
          (state.version + 1) +
          " станет доступна всем подключённым устройствам (" +
          state.devices.length +
          "). Устройства применят её при следующей синхронизации.</p>",
        "Опубликовать",
        async () => {
          state = await api("publish", {
            policy: draft,
            version: state.version,
          });
          draft = structuredClone(state.policy);
        },
      );
    if (op === "export") download("glyftix-policy.json", draft);
    if (op === "import") $("#file").click();
    if (op === "register")
      popup(
        "Подключить устройство",
        '<label>Название компьютера<input id="pc" required maxlength="60" placeholder="Например, Бухгалтерия-01"></label><p>Скачайте файл доступа и передайте его только владельцу этого устройства. В нём хранится секретный ключ подключения. Повторно скачать файл нельзя.</p><pre>python3 -m glyftix.personal agent --config ПУТЬ_К_ФАЙЛУ</pre>',
        "Скачать файл",
        async () => {
          const c = await api("register", { name: $("#pc").value });
          download(c.device + ".device.json", c);
          await loadDevices();
        },
      );
    if (op === "reload") await loadDevices();
    if (op.startsWith("revoke-"))
      popup(
        "Отозвать доступ?",
        "<p>Компьютер перестанет получать обновления. Уже сохранённая политика останется на устройстве.</p>",
        "Отозвать",
        async () => {
          state.devices = (
            await api("revoke", { device: op.slice(7) })
          ).devices;
        },
      );
    if (op === "example" || op === "reset") {
      sample =
        op === "example" ? "ФИО: Иван Примеров; почта: demo@example.org" : "";
      test();
    }
    if (op === "link-browser") {
      b.disabled = true;
      try {
        updateAgent(await api("link-browser"));
        header();
        notify("Расширение привязано. Обновите открытые вкладки с чатами.");
      } finally {
        b.disabled = false;
      }
      return;
    }
    if (op === "refresh") {
      updateAgent(await api("refresh"));
      header();
    }
    if (op === "run") {
      $("#output").innerHTML = "";
      if (!sample.trim()) return notify("Введите текст для проверки");
      const msg = sample;
      b.disabled = true;
      try {
        const r = await api(
          "test",
          agent ? { text: msg } : { text: msg, policy: draft },
        );
        if (page !== "test" || msg !== sample) return;
        $("#output").innerHTML =
          '<div class="row wrap">' +
          pill(risks[r.risk], r.risk) +
          "<b>" +
          r.score +
          "/100</b>" +
          "<h2>" +
          actions[r.action] +
          "</h2></div><p>Совпадений: " +
          r.count +
          " · " +
          r.names.map(esc).join(" · ") +
          "</p>" +
          (r.masked === null
            ? "<p>Результат недоступен по правилам защиты.</p>"
            : '<pre id="masked">' +
              esc(r.masked) +
              "</pre>" +
              button("copy", "Скопировать результат"));
      } finally {
        b.disabled = false;
      }
    }
    if (op === "copy") {
      await navigator.clipboard.writeText($("#masked").textContent);
      notify("Скопировано");
    }
  } catch (err) {
    notify(err.message);
  }
});
window.addEventListener("beforeunload", (e) => {
  if (state && !agent && dirty()) {
    e.preventDefault();
    e.returnValue = true;
  }
});
function updateAgent(next) {
  if (state.version !== next.version) {
    $("#output").innerHTML = "";
    notify("Политика обновлена. Проверьте текст повторно.");
  }
  const changed =
    state.browserLinked !== next.browserLinked || state.denied !== next.denied;
  state = next;
  if (changed) browserLink();
}
async function init() {
  state = await api("state");
  agent = state.role === "agent";
  limited = ["observer", "analyst"].includes(state.role);
  if (limited) page = "incidents";
  if (agent) {
    page = "test";
    setInterval(async () => {
      try {
        updateAgent(await api("state"));
        header();
      } catch {
        $("header").textContent = "Клиент остановлен. Запустите его заново.";
      }
    }, 4000);
  } else draft = structuredClone(state.policy);
  render();
}
init().catch((err) => {
  article.textContent = err.message;
});

const categories = {
  PASSWORD: "Пароль",
  TOKEN: "Токен",
  API_KEY: "Ключ API",
  ONE_TIME_CODE: "Код входа",
  FINGERPRINT: "Отпечаток документа",
  CUSTOM: "Свои правила",
};
const reviewStates = {
  new: "Новый",
  review: "В работе",
  confirmed: "Подтверждён",
  false_positive: "Ложное срабатывание",
  closed: "Закрыт",
};
const roleNames = {
  admin: "Администратор",
  analyst: "Аналитик",
  observer: "Наблюдатель",
};
const when = (stamp) => new Date(stamp * 1000).toLocaleString("ru-RU");
const reviewBadge = (status) =>
  pill(
    reviewStates[status],
    {
      new: "",
      review: "LOW",
      confirmed: "HIGH",
      false_positive: "MEDIUM",
      closed: "ok",
    }[status],
  );

async function accessPage() {
  article.innerHTML =
    heading("Доступ к расследованиям", "Временные ссылки на локальную панель") +
    '<section class="card pad stack"><h2>Выдать доступ</h2><p>Ссылка работает на этом компьютере до 8 часов или до перезапуска панели. Любой, кто получил ссылку, действует под указанным именем.</p>' +
    '<form class="stack" id="issue-link"><div class="two"><label>Имя специалиста<input required maxlength="60" name="person" placeholder="Например, Анна"></label><label>Роль<select name="role"><option value="observer">Наблюдатель</option><option value="analyst">Аналитик</option></select></label></div>' +
    '<p>Наблюдатель видит сводку и статусы. Аналитик также ведёт расследования и может открыть исходные значения с указанием причины.</p><div><button class="primary">Создать ссылку</button></div></form>' +
    '<div id="grant" hidden><label>Ссылка показывается один раз<input readonly></label><div class="row"><button id="copy-grant">Скопировать</button><button id="hide-grant">Скрыть</button></div></div></section>' +
    '<section class="card pad stack"><h2>Активный доступ</h2><div id="grants"></div></section>';
  const list = $("#grants"),
    box = $("#grant"),
    field = box.querySelector("input");
  function hide() {
    box.hidden = true;
    field.value = "";
  }
  $("#hide-grant").onclick = hide;
  $("#copy-grant").onclick = async () => {
    try {
      await navigator.clipboard.writeText(field.value);
      notify("Ссылка скопирована");
    } catch {
      field.select();
    }
  };
  function draw(entries) {
    list.innerHTML =
      entries
        .map(
          (r) =>
            '<div class="row between grant"><div><b>' +
            esc(r.name) +
            "</b><small>" +
            roleNames[r.role] +
            " · " +
            r.id.slice(0, 8) +
            " · до " +
            when(r.expires) +
            '</small></div><button class="danger" data-withdraw="' +
            r.id +
            '">Отозвать</button></div>',
        )
        .join("") || "<p>Активных ссылок нет.</p>";
  }
  list.onclick = async (e) => {
    const id = e.target.closest("[data-withdraw]")?.dataset.withdraw;
    if (!id) return;
    try {
      draw(await api("withdraw", { id }));
      hide();
      notify("Доступ отозван");
    } catch (err) {
      notify(err.message);
    }
  };
  $("#issue-link").onsubmit = async (e) => {
    e.preventDefault();
    const form = e.target;
    const btn = form.querySelector("button");
    btn.disabled = true;
    try {
      const grant = await api("issue", {
        name: form.elements.person.value,
        role: form.elements.role.value,
      });
      field.value = location.origin + "/#" + grant.token;
      box.hidden = false;
      field.select();
      draw(await api("access"));
    } catch (err) {
      notify(err.message);
    } finally {
      btn.disabled = false;
    }
  };
  try {
    draw(await api("access"));
  } catch (err) {
    notify(err.message);
  }
}

const inputChannels = {
  message: "Текст чата",
  table: "Таблица",
  image: "Изображение · OCR",
  document: "Документ",
  gateway: "Шлюз API",
  restore: "Восстановление",
};

function eventAnalysis(r, detail, labels) {
  if (!detail)
    return '<p class="audit-hint">У этой записи нет подробностей распознавания.</p>';
  const sources = {
    rules: "Встроенные правила",
    grid: "Ячейка таблицы",
    uncertain: "Неоднозначное чтение OCR",
    context_engine: "Context Engine",
    ner: "Распознавание сущностей",
    context: "Контекстное правило",
    dictionary: "Словарь",
    regex: "Пользовательский шаблон",
    fingerprint: "Отпечаток документа",
    restore: "Обратная замена",
  };
  const reasons = {
    near: "подпись рядом с номером",
    column: "заголовок столбца",
    above: "подпись над значением",
    paragraph: "локальная модель связала номер с предыдущим предложением",
    lexical: "локальная модель распознала смысл подписи",
    name: "имя и фамилия по форме слов или роли человека",
    insurance: "подпись полиса уточнила совпадение с форматом карты",
    checksum: "верная контрольная сумма",
    grouped: "цифры разбиты на группы",
    date: "дата рядом",
    identity: "упоминание человека",
    noisy: "возможная ошибка в цифрах",
    low_confidence: "низкая уверенность OCR",
  };
  const levels = { high: "Высокая", medium: "Средняя", low: "Низкая" };
  let remaining = r.hits;
  const rows = detail.groups.map(([kind, source, basis, n, level]) => {
    remaining -= n;
    const desc = [sources[source], ...basis.map((v) => reasons[v])]
      .filter(Boolean)
      .join(" · ");
    return (
      '<div class="explain-row"><div><b>' +
      esc(labels[kind] || kind) +
      " × " +
      n +
      "</b><small>" +
      esc(desc) +
      "</small></div>" +
      (level
        ? '<span class="certainty ' +
          level +
          '">Уверенность · ' +
          levels[level] +
          "</span>"
        : "") +
      "</div>"
    );
  });
  return (
    '<section class="event-analysis"><div class="analysis-title"><b>' +
    esc(inputChannels[detail.channel]) +
    "</b><span>Профиль v" +
    r.version +
    (detail.score == null ? "" : " · Риск " + detail.score + "/100") +
    "</span></div>" +
    rows.join("") +
    (remaining > 0 ? "<small>Ещё совпадений · " + remaining + "</small>" : "") +
    (r.action === "RESTORE"
      ? ""
      : '<small class="audit-hint">Уверенность отражает признаки распознавания. Баллы риска задаёт политика.</small>') +
    "</section>"
  );
}

function investigationCard(entry, all, labels, devices, refresh, reveal) {
  const dialog = document.createElement("dialog");
  dialog.className = "case-card";
  document.body.append(dialog);
  dialog.onclose = () => {
    dialog.remove();
    refresh();
  };
  dialog.showModal();
  const editable = state.role !== "observer";
  const site = (r) => (r.site === "documents" ? "Документы Web" : r.site);
  const categories = (r) =>
    r.categories
      .split(",")
      .map((k) => labels[k] || k)
      .join(", ");
  const facts = (r) =>
    [
      r.masked && "Текст заменён",
      r.stopped && "Отправка остановлена",
      r.action === "RESTORE" && "Ответ восстановлен",
    ]
      .filter(Boolean)
      .join(" · ") || "Только обнаружение";
  async function open(r) {
    const ref = { id: r.id, device: r.device };
    dialog.innerHTML = "<p>Открываем запись…</p>";
    try {
      const data = await api("case", ref);
      if (!dialog.open) return;
      const paint = (d) => {
        dialog.innerHTML =
          '<div class="heading"><div><small>ИНЦИДЕНТ · ' +
          esc(r.id.slice(0, 8)) +
          "</small><h2>" +
          esc(devices.get(r.device) || r.device) +
          '</h2></div><button aria-label="Закрыть" class="plain" data-dismiss>' +
          icon("close") +
          "</button></div>" +
          '<div class="row wrap">' +
          reviewBadge(d.status) +
          pill(risks[r.risk], r.risk) +
          "<small>" +
          when(r.ts) +
          "</small></div>" +
          '<dl class="facts"><div><dt>Источник</dt><dd>' +
          esc(site(r)) +
          " · " +
          esc(r.device) +
          "</dd></div><div><dt>Решение</dt><dd>" +
          esc(r.action) +
          " · " +
          facts(r) +
          "</dd></div><div><dt>Данные · " +
          r.hits +
          "</dt><dd>" +
          esc(categories(r)) +
          "</dd></div><div><dt>Правила по категориям</dt><dd>" +
          esc(
            d.rules.join(", ") ||
              (r.action === "RESTORE"
                ? "Обратная замена"
                : r.categories.split(",").includes("FINGERPRINT")
                  ? "Отпечаток документа"
                  : "Нет детализации"),
          ) +
          (r.categories.split(",").includes("CUSTOM")
            ? " · Свои правила"
            : "") +
          "</dd></div></dl>" +
          eventAnalysis(r, d.details, labels) +
          (editable && r.views != null
            ? "<button data-unseal>Показать значения</button>"
            : "") +
          (editable
            ? '<form class="stack case-form"><label>Статус расследования<select name="status">' +
              options(reviewStates, d.status) +
              '</select></label><label>Комментарий<textarea name="note" maxlength="1500" placeholder="Обоснуйте решение. Не указывайте персональные данные и секреты."></textarea></label><div class="row between"><small role="status"></small><button class="primary">Сохранить</button></div></form>' +
              "<h3>История действий</h3>" +
              (d.history
                .map(
                  (h) =>
                    '<div class="case-step"><b>' +
                    esc(h.actor) +
                    "</b> · " +
                    (h.status
                      ? reviewStates[h.status]
                      : "Просмотр исходных значений") +
                    "<small>" +
                    roleNames[h.role] +
                    " · " +
                    when(h.stamp) +
                    "</small><div>" +
                    esc(h.note) +
                    "</div></div>",
                )
                .join("") || "<p>Действий пока нет.</p>")
            : "") +
          "<h3>Похожие события ранее</h3><p>До пяти записей с этого устройства с общей категорией данных.</p>" +
          (d.related
            .map(
              (item) =>
                '<button class="related" data-related="' +
                item.id +
                '"><span>' +
                when(item.ts) +
                " · " +
                esc(site(item)) +
                "<small>" +
                esc(categories(item)) +
                "</small></span><b>" +
                esc(item.action) +
                " →</b></button>",
            )
            .join("") || "<p>Похожих записей нет.</p>");
        dialog.querySelector("[data-dismiss]").onclick = () => dialog.close();
        const unseal = dialog.querySelector("[data-unseal]");
        if (unseal)
          unseal.onclick = () =>
            reveal(r, async () => {
              if (dialog.open) {
                const contents = dialog.firstChild;
                const next = await api("case", ref);
                if (!dialog.open || contents !== dialog.firstChild) return;
                const form = dialog.querySelector("form"),
                  status = form.elements.status.value,
                  note = form.elements.note.value;
                if (next.revision !== d.revision) return;
                paint(next);
                const fresh = dialog.querySelector("form");
                fresh.elements.status.value = status;
                fresh.elements.note.value = note;
              }
            });
        for (const link of dialog.querySelectorAll("[data-related]")) {
          link.onclick = () => {
            const other = all.find(
              (x) => x.device === r.device && x.id === link.dataset.related,
            );
            if (
              other &&
              ((!dialog.querySelector("textarea")?.value &&
                (!editable ||
                  dialog.querySelector("select").value === d.status)) ||
                confirm("Открыть другую карточку без сохранения изменений?"))
            )
              open(other);
          };
        }
        if (!editable) return;
        const form = dialog.querySelector("form");
        form.onsubmit = async (event) => {
          event.preventDefault();
          const btn = form.querySelector("button");
          btn.disabled = true;
          try {
            const next = await api("review", {
              ...ref,
              revision: d.revision,
              status: form.elements.status.value,
              note: form.elements.note.value,
            });
            if (dialog.open && form.isConnected) {
              paint(next);
              dialog.querySelector('[role="status"]').textContent =
                "Изменения сохранены";
              refresh();
            }
          } catch (err) {
            form.querySelector('[role="status"]').textContent = err.message;
          } finally {
            btn.disabled = false;
          }
        };
      };
      paint(data);
      dialog.scrollTop = 0;
    } catch (err) {
      dialog.textContent = err.message;
      const close = document.createElement("button");
      close.textContent = "Закрыть";
      close.onclick = () => dialog.close();
      dialog.append(close);
    }
  }
  open(entry);
}

let period = "week",
  drill = null;
function dashboard() {
  article.innerHTML =
    heading(
      "Обзор защиты",
      "События Web и Gateway на подключённых устройствах",
      '<select aria-label="Период обзора" id="range">' +
        options({ day: "24 часа", week: "7 дней", month: "30 дней" }, period) +
        "</select>",
    ) +
    '<div id="board" class="stack"></div><p role="status" id="board-time">Загрузка журнала…</p>';
  const root = $("#board"),
    stamp = $("#board-time");
  let events = [],
    names = new Map();
  $("#range").onchange = (e) => {
    period = e.target.value;
    draw();
  };
  root.onclick = (e) => {
    const button = e.target.closest("[data-journal]");
    if (!button) return;
    drill = {
      period: period === "month" ? "" : period,
      ...JSON.parse(button.dataset.journal),
    };
    page = "incidents";
    render();
  };
  function draw() {
    const now = Date.now() / 1000,
      days = { day: 1, week: 7, month: 30 }[period],
      start = now - days * 86400;
    const rows = events.filter((r) => r.ts >= start);
    const link = (filters, html, cls = "") =>
      '<button class="' +
      cls +
      '" data-journal="' +
      esc(JSON.stringify(filters)) +
      '">' +
      html +
      "</button>";
    const metric = (title, count, filters) =>
      link(filters, "<span>" + title + "</span><b>" + count + "</b>", "metric");
    const count = (f) => rows.filter(f).length;
    const bars = (title, field, key, label, filters = {}) => {
      const totals = new Map();
      for (const row of rows)
        for (const k of key(row)) totals.set(k, (totals.get(k) || 0) + 1);
      const top = [...totals].sort((a, b) => b[1] - a[1]).slice(0, 5);
      return (
        '<section class="card pad"><h3>' +
        title +
        "</h3>" +
        (top
          .map(([k, n]) =>
            link(
              { ...filters, [field]: k },
              "<span>" +
                esc(label(k)) +
                "</span><b>" +
                n +
                '</b><progress max="' +
                top[0][1] +
                '" value="' +
                n +
                '"></progress>',
              "rank",
            ),
          )
          .join("") || "<p>За период нет событий.</p>") +
        "</section>"
      );
    };
    const bins = Array.from({ length: days === 1 ? 24 : days }, (_, i) => ({
      ts: start + i * (days === 1 ? 3600 : 86400),
      total: 0,
      masked: 0,
      stopped: 0,
    }));
    for (const r of rows) {
      const bin =
        bins[
          Math.min(
            bins.length - 1,
            Math.floor((r.ts - start) / (days === 1 ? 3600 : 86400)),
          )
        ];
      bin.total++;
      bin.masked += r.masked;
      bin.stopped += r.stopped;
    }
    const peak = Math.max(1, ...bins.map((b) => b.total));
    const chart = bins
      .map((b, i) => {
        const date = new Date(b.ts * 1000);
        const label =
          days === 1
            ? date.toLocaleTimeString("ru-RU", {
                hour: "2-digit",
                minute: "2-digit",
              })
            : date.toLocaleDateString("ru-RU", {
                day: "2-digit",
                month: "2-digit",
              });
        const desc =
          when(b.ts) +
          " · всего " +
          b.total +
          ", замен " +
          b.masked +
          ", остановок " +
          b.stopped;
        return (
          '<div title="' +
          desc +
          '" aria-label="' +
          desc +
          '"><svg viewBox="0 0 30 100" preserveAspectRatio="none">' +
          ["total", "masked", "stopped"]
            .map((k, j) => {
              const height = (96 * b[k]) / peak;
              return (
                '<rect x="' +
                (j * 9 + 2) +
                '" y="' +
                (100 - height) +
                '" width="8" height="' +
                height +
                '" rx="1" fill="' +
                ["#6860d9", "#159687", "#ce4268"][j] +
                '"/>'
              );
            })
            .join("") +
          "</svg><small>" +
          (i % Math.ceil(bins.length / 5) === 0 ? label : "") +
          "</small></div>"
        );
      })
      .join("");
    const labels = {
      ...Object.fromEntries(
        (state.policy?.rules || [])
          .filter((r) => r.type === "builtin")
          .map((r) => [r.id, r.name]),
      ),
      ...state.labels,
      ...categories,
    };
    const falseCount = count((r) => r.review === "false_positive"),
      decided = falseCount + count((r) => r.review === "confirmed");
    root.innerHTML =
      '<div id="metrics">' +
      metric("Все события", rows.length, {}) +
      metric(
        "Критический риск",
        count((r) => r.risk === "CRITICAL"),
        { risk: "CRITICAL" },
      ) +
      metric(
        "Замены",
        count((r) => r.masked),
        { status: "masked" },
      ) +
      metric(
        "Остановки",
        count((r) => r.stopped),
        { status: "stopped" },
      ) +
      "</div>" +
      '<section class="card pad"><div class="row wrap between"><h3>Динамика событий</h3><div class="legend"><span>Все</span><span>Замены</span><span>Остановки</span></div></div>' +
      (rows.length
        ? '<div class="trend">' +
          chart +
          "</div><small>Пик · " +
          peak +
          " за " +
          (days === 1 ? "час" : "24 часа") +
          ". Подписи обозначают начало интервала.</small>"
        : "<p>Пока нет событий за выбранный период. Проверьте подключение Web или Gateway к Personal.</p>") +
      '</section><div class="overview-grid"><section class="card pad"><h3>Очередь расследований</h3>' +
      Object.entries(reviewStates)
        .map(([k, v]) =>
          link(
            { review: k },
            "<span>" +
              v +
              "</span><b>" +
              count((r) => r.review === k) +
              " →</b>",
            "queue",
          ),
        )
        .join("") +
      "<p>Ложные срабатывания · " +
      (decided
        ? Math.round((falseCount * 100) / decided) +
          "% (" +
          falseCount +
          " из " +
          decided +
          ")"
        : "нет решений") +
      ". Учитываются текущие статусы «Подтверждён» и «Ложное срабатывание».</p></section>" +
      bars(
        "Частые категории",
        "category",
        (r) => r.categories.split(","),
        (k) => labels[k] || k,
      ) +
      bars(
        "Сервисы",
        "site",
        (r) => [r.site],
        (k) => ({ documents: "Документы Web", gateway: "Gateway" })[k] || k,
      ) +
      bars(
        "Устройства с критическими событиями",
        "device",
        (r) => (r.risk === "CRITICAL" ? [r.device] : []),
        (k) => names.get(k) || k,
        { risk: "CRITICAL" },
      ) +
      "</div><small>Включены обратные замены. Одно событие может относиться к нескольким категориям. Срабатывание не доказывает отправку данных.</small>";
  }
  async function poll() {
    if (!root.isConnected) return;
    try {
      const [data, profile] = await Promise.all([
        api("incidents"),
        api("state"),
      ]);
      if (!root.isConnected) return;
      events = data.events;
      names = new Map([
        ["local", "Этот компьютер"],
        ...profile.devices.map((d) => [d.id, d.name]),
      ]);
      draw();
      stamp.textContent =
        "Обновлено в " +
        new Date().toLocaleTimeString("ru-RU") +
        " · каждые 15 секунд";
    } catch (err) {
      stamp.textContent = "Обзор не обновлён. " + err.message;
    }
    if (root.isConnected) setTimeout(poll, 15000);
  }
  poll();
}

function incidents() {
  article.innerHTML =
    heading(
      "Инциденты",
      "Срабатывания расширения за последние 30 дней",
      '<div class="row">' +
        button("recheck", "Обновить") +
        button("csv", "Скачать CSV", "file", "primary") +
        "</div>",
    ) +
    '<p id="audit-live" role="status">Подключаем журнал…</p><section id="audit"></section>';
  const root = $("#audit"),
    csv = $('[data-do="csv"]'),
    refresh = $('[data-do="recheck"]');
  let all = [],
    selected = [],
    index = 0;
  const size = 25;
  const params = drill || {};
  drill = null;
  const labels = {
    ...Object.fromEntries(
      (state.policy?.rules || [])
        .filter((r) => r.type === "builtin")
        .map((r) => [r.id, r.name]),
    ),
    ...state.labels,
    ...categories,
  };
  const deviceNames = new Map([["local", "Этот компьютер"]]);
  root.addEventListener("click", async (event) => {
    const trigger = event.target.closest("[data-evidence],[data-case]");
    if (!trigger || modal.open) return;
    const id = trigger.dataset.evidence || trigger.dataset.case,
      device = trigger.dataset.source;
    const entry = all.find((r) => r.id === id && r.device === device);
    if (!entry) return;
    if (trigger.dataset.case)
      return investigationCard(entry, all, labels, deviceNames, update, reveal);
    reveal(entry);
  });
  async function reveal(entry, after) {
    const { id, device } = entry;
    const reason =
      state.role === "analyst"
        ? prompt(
            "Укажите причину просмотра без персональных данных (до 300 символов)",
          )
        : "";
    if (reason === null) return;
    const dialog = document.createElement("dialog");
    dialog.className = "investigation";
    dialog.innerHTML =
      '<h2>Исходные значения</h2><p></p><div class="matches">Открываем запись…</div><small>Просмотр регистрируется. Окно закроется через 60 секунд или при смене вкладки.</small><button class="primary">Скрыть и закрыть</button>';
    dialog.querySelector("p").textContent = [
      deviceNames.get(device) || device,
      entry.site,
      new Date(entry.ts * 1000).toLocaleString("ru-RU"),
    ].join(" · ");
    document.body.append(dialog);
    const close = () => dialog.close();
    const timer = setTimeout(close, 60000);
    dialog.querySelector("button").onclick = close;
    document.addEventListener("visibilitychange", close);
    window.addEventListener("pagehide", close);
    dialog.onclose = () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", close);
      window.removeEventListener("pagehide", close);
      dialog.replaceChildren();
      dialog.remove();
      update();
      after?.().catch(() => {});
    };
    dialog.showModal();
    const box = dialog.querySelector(".matches");
    try {
      const data = await api("reveal", { device, id, reason });
      if (!dialog.open) return;
      box.replaceChildren();
      for (const [kind, value] of data.values) {
        const row = document.createElement("div");
        const label = document.createElement("small");
        label.textContent = (labels[kind] || kind) + " → [" + kind + "]";
        const original = document.createElement("code");
        original.textContent = value;
        row.append(label, original);
        box.append(row);
      }
    } catch (err) {
      box.textContent = err.message;
    }
  }
  function filters() {
    const devices = {},
      kinds = {},
      sites = {};
    for (const row of all) {
      devices[row.device] = deviceNames.get(row.device) || row.device;
      sites[row.site] = row.site === "documents" ? "Документы Web" : row.site;
      for (const k of row.categories.split(",")) kinds[k] = labels[k] || k;
    }
    const select = (name, label, values, placeholder) =>
      "<label>" +
      label +
      '<select id="audit-' +
      name +
      '" data-filter="' +
      name +
      '">' +
      options({ "": placeholder, ...values }, params[name] || "") +
      "</select></label>";
    root.innerHTML =
      '<div id="metrics"></div><div class="card"><div class="audit-filters">' +
      select(
        "period",
        "Период",
        { day: "24 часа", week: "7 дней" },
        "30 дней",
      ) +
      select("device", "Устройство", devices, "Все устройства") +
      select("site", "Сервис", sites, "Все сервисы") +
      select("category", "Категория", kinds, "Все категории") +
      select(
        "risk",
        "Риск",
        Object.fromEntries(Object.entries(risks).filter(([k]) => k !== "NONE")),
        "Все уровни",
      ) +
      select(
        "action",
        "Решение",
        {
          BLOCK: "Блокировка",
          MASK: "Маскирование",
          WARN: "Предупреждение",
          INFORM: "Уведомление",
          RESTORE: "Восстановление ответа",
        },
        "Все решения",
      ) +
      select(
        "status",
        "Событие",
        {
          masked: "Замена",
          ...(state.role !== "observer"
            ? { available: "Есть исходные значения" }
            : {}),
          stopped: "Попытка остановлена",
          only: "Только обнаружение",
        },
        "Все события",
      ) +
      select("review", "Расследование", reviewStates, "Все статусы") +
      button("clear-audit", "Сбросить фильтры", "", "plain") +
      "</div>" +
      '<div class="table" id="log-table"></div><div class="tool" id="pager"></div></div>' +
      "<p>Время показано в вашем часовом поясе. Срабатывание в черновике не означает отправку. Исходные значения доступны для отдельных замен после включения сбора в профиле. В CSV выгружаются только метаданные.</p>";
    for (const el of root.querySelectorAll("select")) {
      params[el.dataset.filter] = el.value;
      el.onchange = () => {
        params[el.dataset.filter] = el.value;
        index = 0;
        renderLog();
      };
    }
    $('[data-do="clear-audit"]').onclick = () => {
      for (const el of root.querySelectorAll("select"))
        params[el.dataset.filter] = el.value = "";
      index = 0;
      renderLog();
    };
  }
  function renderLog() {
    const p = params;
    const since =
      Date.now() / 1000 - ({ day: 1, week: 7 }[p.period] || 30) * 86400;
    selected = all.filter(
      (r) =>
        r.ts >= since &&
        ["risk", "device", "site", "action", "review"].every(
          (k) => !p[k] || r[k] === p[k],
        ) &&
        (!p.category || r.categories.split(",").includes(p.category)) &&
        (!p.status ||
          (p.status === "available"
            ? r.views != null
            : p.status === "only"
              ? r.action !== "RESTORE" && !r.masked && !r.stopped
              : r[p.status])),
    );
    index = Math.min(
      index,
      Math.max(0, Math.ceil(selected.length / size) - 1) * size,
    );
    csv.disabled = !selected.length;
    const metric = (title, value, cls) =>
      "<div><span>" +
      title +
      '</span><b class="' +
      cls +
      '">' +
      value +
      "</b></div>";
    $("#metrics").innerHTML =
      metric("Срабатывания", selected.length, "") +
      metric(
        "Критический риск",
        selected.filter((r) => r.risk === "CRITICAL").length,
        "danger",
      ) +
      metric("Текст заменён", selected.filter((r) => r.masked).length, "") +
      metric(
        "Отправка остановлена",
        selected.filter((r) => r.stopped).length,
        "",
      );
    const rows = selected.slice(index, index + size).map((r) => {
      const time = new Date(r.ts * 1000);
      const notes = [
        r.action === "RESTORE" && "Ответ восстановлен локально",
        r.masked && "Текст заменён",
        r.stopped && "Отправка остановлена",
      ].filter(Boolean);
      return (
        "<tr><td>" +
        time.toLocaleTimeString("ru-RU") +
        "<small>" +
        time.toLocaleDateString("ru-RU") +
        "</small></td><td>" +
        esc(deviceNames.get(r.device) || r.device) +
        "<small>" +
        esc(r.site === "documents" ? "Документы Web" : r.site) +
        (r.channel ? "<br>" + esc(inputChannels[r.channel]) : "") +
        "</small></td><td>" +
        esc(
          r.categories
            .split(",")
            .map((k) => labels[k] || k)
            .join(", "),
        ) +
        "<small>Совпадений · " +
        r.hits +
        "</small>" +
        (r.views != null
          ? '<button class="reveal-values" data-evidence="' +
            r.id +
            '" data-source="' +
            esc(r.device) +
            '">Показать значения</button>' +
            (r.views
              ? "<small>Просмотров · " +
                r.views +
                " · " +
                new Date(r.last_view * 1000).toLocaleString("ru-RU") +
                "</small>"
              : "")
          : r.masked && state.role !== "observer"
            ? "<small>Исходные значения не сохранены</small>"
            : "") +
        "</td><td>" +
        (r.action === "RESTORE" ? "—" : pill(risks[r.risk], r.risk)) +
        (r.score == null ? "" : "<small>" + r.score + "/100</small>") +
        "</td><td>" +
        esc(r.action) +
        "<small>" +
        (notes.join(" · ") || "Только обнаружение") +
        "</small></td><td>" +
        reviewBadge(r.review) +
        '<button class="reveal-values" data-case="' +
        r.id +
        '" data-source="' +
        esc(r.device) +
        '">Карточка →</button></td></tr>'
      );
    });
    $("#log-table").innerHTML = rows.length
      ? "<table><thead><tr><th>Время</th><th>Источник</th><th>Данные</th><th>Риск</th><th>Решение и событие</th><th>Расследование</th></tr></thead><tbody>" +
        rows.join("") +
        "</tbody></table>"
      : '<div class="audit-empty"><h3>' +
        (all.length ? "Нет совпадений" : "Журнал пока пуст") +
        "</h3><p>" +
        (all.length
          ? "Измените фильтры или период."
          : "Здесь появятся срабатывания расширения в чатах. Приватный черновик и тесты правил не записываются.") +
        "</p></div>";
    $("#pager").innerHTML =
      '<small aria-live="polite">' +
      (selected.length
        ? index + 1 + "–" + (index + rows.length) + " из " + selected.length
        : "0 записей") +
      '</small><div class="row">' +
      button("prev-log", "Назад") +
      button("next-log", "Далее") +
      "</div>";
    const prev = $('[data-do="prev-log"]'),
      next = $('[data-do="next-log"]');
    prev.disabled = index === 0;
    next.disabled = index + size >= selected.length;
    prev.onclick = () => {
      index -= size;
      renderLog();
    };
    next.onclick = () => {
      index += size;
      renderLog();
    };
  }
  csv.onclick = () => {
    // Only validated codes, timestamps, numeric fields and pseudonymous IDs.
    const fields = [
      "id",
      "ts",
      "device",
      "site",
      "categories",
      "hits",
      "risk",
      "action",
      "masked",
      "stopped",
      "review",
      "version",
      "channel",
      "score",
    ];
    const lines = [fields.map((k) => (k === "ts" ? "time_utc" : k)).join(";")];
    for (const row of selected)
      lines.push(
        fields
          .map((k) => {
            const value = String(
              k === "ts" ? new Date(row.ts * 1000).toISOString() : (row[k] ?? ""),
            );
            return (
              '"' +
              (/^\s*[=+@-]/.test(value) ? "'" : "") +
              value.replaceAll('"', '""') +
              '"'
            );
          })
          .join(";"),
      );
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
      new Blob(["\uFEFF", lines.join("\r\n")], {
        type: "text/csv;charset=utf-8",
      }),
    );
    link.download =
      "glyftix-incidents-" + new Date().toISOString().slice(0, 10) + ".csv";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
  };
  const live = $("#audit-live");
  let nextPoll, previous;
  csv.disabled = true;
  async function update() {
    if (!root.isConnected || refresh.disabled) return;
    clearTimeout(nextPoll);
    refresh.disabled = true;
    try {
      const data = await api("incidents");
      if (!root.isConnected) return;
      const signature = JSON.stringify(data.events);
      if (signature !== previous) {
        const snapshot = await api("state");
        if (!root.isConnected) return;
        deviceNames.clear();
        deviceNames.set("local", "Этот компьютер");
        for (const d of snapshot.devices) deviceNames.set(d.id, d.name);
        all = data.events;
        const focus = document.activeElement?.dataset.filter;
        filters();
        renderLog();
        if (focus)
          root
            .querySelector('[data-filter="' + focus + '"]')
            ?.focus({ preventScroll: true });
        previous = signature;
      }
      live.classList.remove("danger");
      live.textContent =
        "Журнал · проверено в " +
        new Date().toLocaleTimeString("ru-RU") +
        " · автообновление каждые 5 с";
    } catch (err) {
      live.classList.add("danger");
      live.textContent = "Журнал не обновлён. " + err.message;
    } finally {
      refresh.disabled = false;
      if (root.isConnected) nextPoll = setTimeout(poll, 5000);
    }
  }
  function poll() {
    if (!root.isConnected) return;
    if (document.hidden) nextPoll = setTimeout(poll, 5000);
    else update();
  }
  refresh.onclick = update;
  update();
}
