(() => {
  // Reattaching to a live tab must never duplicate event handlers.
  if (globalThis.__glyftixReconnect) {
    globalThis.__glyftixReconnect();
    return;
  }
  const vault = globalThis.glyftixVault;
  const chatGPT = location.hostname === "chatgpt.com";
  const adapters = {
    "chatgpt.com": [
      [
        "#prompt-textarea",
        '[data-composer-markdown][contenteditable="true"]',
        'textarea[aria-label*="ChatGPT" i]',
        "textarea#mobile-composer-prompt",
        "textarea[data-mobile-composer-prompt]",
        '[data-composer-editor-host] textarea[name="prompt"]',
        'textarea[data-id="root"]',
        '[data-testid="composer-text-input"]',
        '[data-testid="composer"] [contenteditable]',
        "#thread-bottom [contenteditable]",
        "#thread-bottom textarea",
        "form [contenteditable].ProseMirror",
        "main .ProseMirror[contenteditable]",
        '[contenteditable][data-lexical-editor="true"][role="textbox"]',
        'form:has(#composer-submit-button, [data-testid="send-button"]) :is(textarea,[contenteditable])',
      ].join(","),
      'button[data-testid="send-button"],button#composer-submit-button,button[data-composer-send-button]',
    ],
    "claude.ai": [
      'div.ProseMirror[contenteditable=true],[data-testid="chat-input"][contenteditable=true],fieldset textarea',
      'button[data-testid="send-button"],button[data-testid="send-message-button"]',
    ],
    "chat.deepseek.com": [
      "textarea#chat-input,main textarea[placeholder],textarea.ds-scroll-area",
      '[data-testid="send-button"],[role="button"][data-action="send"]',
    ],
    "gemini.google.com": [
      "rich-textarea [role=textbox][contenteditable=true],.ql-editor[contenteditable=true]",
      'button.send-button,button[data-test-id="send-button"]',
    ],
  };
  if (!Object.hasOwn(adapters, location.hostname)) return;
  const [selector, sendSelector] = adapters[location.hostname];
  const send =
    sendSelector +
    ',[aria-label^="Send" i],[aria-label^="Отправить" i],[aria-label^="Envoyer" i],[aria-label^="发送"],button[type=submit]';
  const host = document.createElement("div");
  host.setAttribute("data-glyftix", "personal");
  const root = host.attachShadow({ mode: "closed" });
  // Create the panel without HTML parsing sinks, including on Trusted Types pages.
  const style = document.createElement("style");
  style.textContent = `
 :host{all:initial!important;position:fixed!important;z-index:2147483646!important;left:var(--gx-left,auto)!important;top:var(--gx-top,auto)!important;right:var(--gx-right,16px)!important;bottom:var(--gx-bottom,104px)!important;display:block!important; font:14px/1.45 Arial,sans-serif!important;color:#1b2144!important}
 *{box-sizing:border-box}button{font:inherit;cursor:pointer;background:white;border:0;color:inherit;font-weight:600}
 #badge{display:flex;align-items:center;gap:6px;border-radius:26px;box-shadow:0 3px 20px #11143922;border:1px solid #dedff4;padding:1px 6px;float:right;position:relative;touch-action:none;user-select:none}
 #badge:has(#count:empty):has(#recording[hidden]){background:transparent;box-shadow:none;border-color:transparent;padding:0}
 #mascot{display:block;width:68px;height:68px;pointer-events:none;filter:drop-shadow(0 1px 2px #ffffffb0) drop-shadow(0 3px 5px #17145228)}
 #mascot svg{display:block;width:100%;height:100%}
 #hideMascot{color:#5554ae;font-size:12px;padding:4px}
 #badge img{width:42px;height:42px;object-fit:contain}
 #count{background:#eeefff;color:#3b3d87;border-radius:20px;padding:2px 6px;font-size:12px}#count:empty{display:none}
 #panel{width:min(326px,calc(100vw - 32px));margin-bottom:10px;background:white;border:1px solid #e3e3f3;box-shadow:0 10px 38px #19194422;border-radius:20px;padding:17px;max-height:calc(100vh - 200px);overflow:auto}
 [hidden]{display:none!important}.line{display:flex;align-items:center;justify-content:space-between}#brand{width:110px}
 #close{font-size:21px;color:#686b86}h3{font-size:17px;margin:12px 0 6px}p{margin:6px 0;color:#575c77;overflow-wrap:anywhere}
 pre{border-radius:10px;background:#f3f4fc;padding:10px;overflow-wrap:anywhere;white-space:pre-wrap;max-height:145px;overflow:auto;font:inherit}
 #replace,#retry{padding:10px;border-radius:10px;margin-top:8px;width:100%;font-size:13px;background:#5954ce;color:white}
 small{display:block;color:#656986;font-size:11px;margin-top:12px}
 @media(max-width:700px){:host{bottom:var(--gx-bottom,145px)!important;right:var(--gx-right,8px)!important}#mascot{width:54px;height:54px}#badge img{width:32px;height:32px}#panel{max-height:calc(100dvh - 215px)}}
 `;
  root.append(style);
  function node(parent, tag, id = "", label = "") {
    const child = document.createElement(tag);
    if (id) child.id = id;
    if (label) child.textContent = label;
    if (tag === "button") child.type = "button";
    parent.append(child);
    return child;
  }
  const panel = node(root, "div", "panel");
  panel.hidden = true;
  const line = node(panel, "div");
  line.className = "line";
  node(line, "img", "brand").alt = "glyftix";
  node(line, "button", "close", "×").setAttribute("aria-label", "Свернуть");
  node(panel, "h3").setAttribute("role", "status");
  node(panel, "p");
  node(panel, "pre").hidden = true;
  node(panel, "button", "replace", "Заменить в поле");
  node(panel, "button", "retry", "Повторить проверку");
  node(panel, "small");
  const badge = node(root, "button", "badge");
  const fallback = node(badge, "img");
  fallback.alt = "";
  const art = node(badge, "span", "mascot");
  const hideMascot = node(panel, "button", "hideMascot", "Спрятать маскота");
  node(badge, "span", "count");
  const recording = node(badge, "span", "recording", "Журнал замен");
  recording.hidden = true;
  const disclosure =
    "Администратор Personal может посмотреть исходные значения замен.";
  function showPolicy(info) {
    if (typeof info?.collectValues === "boolean")
      recording.hidden = !info.collectValues;
    recording.title = disclosure;
  }
  chrome.runtime
    .sendMessage({ op: "status" })
    .then(showPolicy)
    .catch(() => {});
  const $ = (s) => root.querySelector(s),
    asset = (n) => chrome.runtime.getURL("assets/" + n + ".png");
  $("#brand").src = asset("brand");
  let mascot;
  function animate(method, ...args) {
    try {
      return mascot?.[method](...args);
    } catch {
      mascot = null;
      fallback.hidden = false;
      art.hidden = hideMascot.hidden = true;
    }
  }
  try {
    mascot = globalThis.glyftixMascot?.(host, badge, art, panel);
  } catch {}
  fallback.hidden = !!mascot;
  art.hidden = hideMascot.hidden = !mascot;
  globalThis.glyftixAnimate = animate;
  let editor,
    revision = 0,
    timer,
    result,
    last = "",
    stopped = false,
    awaitingFocus = false,
    checkedAt = 0,
    composing = false;
  const read = (el) =>
    el instanceof HTMLTextAreaElement ? el.value : el.innerText;
  const open = (visible) => {
    $("#panel").hidden = !visible;
    $("#badge").setAttribute("aria-expanded", String(visible));
  };
  function draw(pic, title, message = "", count = "", scene) {
    const pose =
      scene ??
      {
        wave: "idle",
        scan: "scan",
        block: "block",
        approve: "safe",
        redact: "detected",
        think: "offline",
      }[pic];
    hideMascot.hidden = !mascot || !["idle", "safe", "mask"].includes(pose);
    animate("status", pose);
    $("#badge img").src = asset(pic);
    $("#badge").title =
      "glyftix · " + title + (recording.hidden ? "" : " · " + disclosure);
    $("#badge").setAttribute("aria-label", $("#badge").title);
    $("#count").textContent = count;
    $("h3").textContent = title;
    $("p").textContent = message;
    const preview =
      result?.count > 0 && result.action === "INFORM" && result.masked != null;
    $("pre").hidden = !preview;
    $("pre").textContent = preview ? result.masked : "";
    $("#replace").hidden = !preview;
    $("#retry").hidden = !result?.error;
    $("small").textContent = result?.profile
      ? result.version
        ? result.profile
        : "Базовые правила"
      : "Текст проверяется на этом компьютере";
    if (!recording.hidden) $("small").textContent += " · " + disclosure;
  }
  function display() {
    if (result.error)
      return draw("think", "Проверка не завершена", result.error, "!");
    if (!result.count)
      return draw(
        "approve",
        "Совпадений нет",
        "Проверьте текст перед отправкой.",
      );
    const blocked = result.action === "BLOCK";
    draw(
      blocked ? "block" : "redact",
      {
        BLOCK: "Отправка остановлена",
        WARN: "Проверьте данные",
        MASK: "Скройте данные",
        INFORM: "Обнаружены данные",
      }[result.action],
      (Number.isInteger(result.score)
        ? "Риск " + result.score + "/100 · "
        : "") +
        result.names.join(" · ") +
        (blocked ? ". Измените текст вручную." : ". Вариант замены ниже."),
      String(result.count),
    );
  }
  function mark(event, flag) {
    if (event)
      chrome.runtime
        .sendMessage({ op: "incident", event, flag })
        .catch(() => {});
  }
  function check(el, delay = 420, afterMask = false) {
    if (!chrome.runtime?.id) return;
    if (editor !== el) open(false);
    editor = el;
    last = read(el);
    result = null;
    awaitingFocus = false;
    stopped = false;
    const ticket = ++revision;
    clearTimeout(timer);
    mount();
    if (!last.trim()) {
      open(false);
      draw("wave", "Готов к проверке", "Введите текст запроса.");
      return;
    }
    draw(
      "scan",
      "Проверяю…",
      "Дождитесь результата.",
      "",
      delay ? "typing" : "scan",
    );
    timer = setTimeout(async () => {
      if (ticket !== revision || !el.isConnected) return;
      animate("status", "scan");
      let response;
      const session = vault.state().session;
      try {
        response = await chrome.runtime.sendMessage({
          op: "scan",
          text: last,
          ...vault.scanOptions(),
        });
      } catch {}
      if (ticket !== revision || !el.isConnected) return;
      if (read(el) !== last || session !== vault.state().session) {
        check(el);
        return;
      }
      checkedAt = Date.now();
      result = response || {
        error: "Обновите страницу и проверьте подключение.",
      };
      result.session = session;
      showPolicy(result);
      if (stopped) mark(result.event, "stopped");
      if (!result.error && ["WARN", "MASK"].includes(result.action)) {
        if (afterMask || !result.masked || result.masked === last) {
          manual("После замены остались совпадения. Исправьте текст вручную.");
        } else if (
          document.activeElement !== el &&
          !el.contains(document.activeElement)
        ) {
          awaitingFocus = true;
          manual("Нажмите в поле сообщения для автоматической замены.");
        } else if (!composing) {
          replace(el);
        }
        return;
      }
      if (!result.error && afterMask && result.action === "ALLOW") {
        draw(
          "approve",
          "Данные скрыты",
          "Текст проверен повторно. Проверьте замену перед отправкой.",
          "",
          "mask",
        );
        open(false);
      } else {
        display();
        if (result.error || result.action === "BLOCK") open(true);
      }
    }, delay);
  }
  function usable(el) {
    return (
      el instanceof HTMLElement &&
      (el instanceof HTMLTextAreaElement || el.isContentEditable) &&
      !el.closest("[hidden],[inert],[aria-hidden=true]") &&
      el.getClientRects().length > 0 &&
      getComputedStyle(el).visibility !== "hidden"
    );
  }
  function find(e) {
    for (const node of e.composedPath()) {
      if (node instanceof HTMLElement && node.matches(selector) && usable(node))
        return node;
    }
    return null;
  }
  function mount() {
    if (!host.isConnected && document.body) {
      document.body.append(host);
      animate("mount");
    }
  }
  document.addEventListener(
    "focusin",
    (e) => {
      const el = find(e);
      if (el && (awaitingFocus || el !== editor || read(el) !== last))
        check(el);
    },
    true,
  );
  document.addEventListener(
    "compositionstart",
    (e) => {
      if (find(e)) {
        composing = true;
        clearTimeout(timer);
        revision++;
        result = null;
      }
    },
    true,
  );
  document.addEventListener(
    "compositionend",
    (e) => {
      composing = false;
      const el = find(e);
      if (el) check(el);
    },
    true,
  );
  document.addEventListener(
    "input",
    (e) => {
      const el = find(e);
      if (el && !e.isComposing && !composing) check(el);
    },
    true,
  );
  function guard(e, el) {
    if (globalThis.glyftixUploads?.busy()) {
      e.preventDefault();
      e.stopImmediatePropagation();
      return;
    }
    if (!chrome.runtime?.id) return;
    if (!el || !el.isConnected || !read(el)?.trim()) return;
    if (
      editor !== el ||
      read(el) !== last ||
      (result && Date.now() - checkedAt > 30000)
    )
      check(el, 0);
    if (
      !composing &&
      !result?.error &&
      ["ALLOW", "INFORM"].includes(result?.action)
    ) {
      if (e.isTrusted) vault.sent(last);
      return;
    }
    if (!stopped) mark(result?.event, "stopped");
    stopped = true;
    e.preventDefault();
    e.stopImmediatePropagation();
    open(true);
  }
  window.addEventListener(
    "keydown",
    (e) => {
      if (e.key === "Escape") open(false);
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing && !composing)
        guard(e, find(e));
    },
    true,
  );
  function visibleEditor(scope = document) {
    if (editor && scope.contains(editor) && usable(editor)) return editor;
    return Array.from(scope.querySelectorAll(selector)).find(usable);
  }
  window.addEventListener(
    "submit",
    (e) => {
      if (!(e.target instanceof HTMLFormElement)) return;
      const field = visibleEditor(e.target);
      if (field) guard(e, field);
      else if (e.target.querySelector(sendSelector)) guard(e, visibleEditor());
    },
    true,
  );
  function intercept(e) {
    const target = e.target.closest?.(send);
    if (!target || target === host) return;
    const field = target.form && visibleEditor(target.form);
    if (field || !target.form || target.matches(sendSelector))
      guard(e, field || visibleEditor());
  }
  for (const name of ["pointerdown", "mousedown", "click"])
    window.addEventListener(name, intercept, true);
  $("#badge").onclick = (e) => {
    if (animate("click", e) !== false) open($("#panel").hidden);
  };
  hideMascot.onclick = () => {
    open(false);
    animate("hide");
  };
  $("#close").onclick = () => open(false);
  $("#retry").onclick = () => {
    if (editor) check(editor, 0);
  };
  function manual(message) {
    draw("block", "Отправка остановлена", message);
    open(true);
  }
  $("#replace").onclick = () => {
    if (result?.action === "INFORM") replace(editor);
  };
  function replace(el) {
    if (!result?.masked || !el?.isConnected || read(el) !== last) {
      if (el?.isConnected) check(el, 0);
      return;
    }
    const event = result.event;
    const scan = result;
    const ticket = revision;
    el.focus();
    if (ticket !== revision || composing || !el.isConnected) return;
    if (read(el) !== last) return check(el, 0);
    if (
      el.isContentEditable &&
      el.querySelector(
        'img,video,audio,[contenteditable="false"],[data-mention]',
      )
    ) {
      return manual(
        "В сообщении есть вложенные элементы. Исправьте текст вручную, чтобы не потерять их.",
      );
    }
    const value = vault.mask(scan.session, last, scan) ?? scan.masked;
    if (el instanceof HTMLTextAreaElement) {
      Object.getOwnPropertyDescriptor(
        HTMLTextAreaElement.prototype,
        "value",
      ).set.call(el, value);
      el.setSelectionRange(value.length, value.length);
      el.dispatchEvent(
        new InputEvent("input", {
          inputType: "insertReplacementText",
          bubbles: true,
          data: value,
        }),
      );
    } else {
      // Use browser editing so contenteditable editors receive an undoable transaction.
      const range = document.createRange();
      range.selectNodeContents(el);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      document.execCommand("insertText", false, value);
    }
    // A replacement may fire input synchronously. Invalidate that pending
    // scan and allow only one automatic rewrite per draft revision.
    if (editor !== el || !el.isConnected || composing) return;
    if (read(el) === last && last !== value && ticket === revision) {
      return manual("Редактор не принял замену. Исправьте текст вручную.");
    }
    if (read(el) === value) mark(event, "masked");
    check(el, 0, true);
  }
  // ChatGPT replaces the composer on navigation and may leave an empty
  // hidden textarea in the same form as the active contenteditable.
  let route = location.pathname;
  function reconcile() {
    if (route !== location.pathname) {
      route = location.pathname;
      if (["/", "/new", "/app"].includes(route)) animate("greet");
    }
    if (editor && !usable(editor)) {
      clearTimeout(timer);
      revision++;
      last = "";
      result = null;
      editor = null;
      composing = false;
      open(false);
      $("pre").textContent = "";
      animate("pause");
      host.remove();
    }
    if (!chrome.runtime?.id) {
      animate("pause");
      host.remove();
      return;
    }
    if (!editor) {
      const el = visibleEditor();
      if (el) check(el);
      else if (chatGPT && document.body && !host.isConnected) {
        mount();
        draw(
          "think",
          "Ищу поле сообщения",
          "Нажмите в поле чата. Если оно не определилось, используйте приватный черновик.",
          "?",
        );
        $("small").textContent = "Проверка поля ещё не активна";
      }
    } else {
      mount();
      if (!composing && read(editor) !== last) check(editor);
    }
  }
  let frame = 0;
  function schedule() {
    if (!frame)
      frame = requestAnimationFrame(() => {
        frame = 0;
        reconcile();
      });
  }
  const observer = new MutationObserver((records) => {
    if (
      !editor ||
      !editor.isConnected ||
      !host.isConnected ||
      records.some(
        (r) =>
          editor.contains(r.target) ||
          (r.type === "attributes" && r.target.contains(editor)),
      )
    )
      schedule();
  });
  observer.observe(document, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
    attributeFilter: [
      "contenteditable",
      "hidden",
      "aria-hidden",
      "id",
      "role",
      "data-testid",
    ],
  });
  chrome.runtime.onMessage.addListener((message, sender, reply) => {
    if (sender.id !== chrome.runtime.id) return;
    if (
      [
        chrome.runtime.getURL("popup.html"),
        chrome.runtime.getURL("documents.html"),
      ].includes(sender.url)
    ) {
      if (message.op === "clearVault") {
        if (message.session === vault.state().session)
          vault.clear("Соответствия удалены вручную.");
        return void reply(vault.state());
      }
      if (message.op === "vaultStatus") return void reply(vault.state());
      if (message.op === "restore")
        return void reply(vault.restore(message.session, message.text));
      if (message.op === "draftMask")
        return void reply({
          masked: vault.mask(message.session, message.text, message.result),
        });
    }
    if (message.op === "editorStatus") {
      reconcile();
      reply({
        detected: !!editor,
        version: chrome.runtime.getManifest().version,
        vault: vault.state(),
      });
    }
  });
  window.addEventListener("pageshow", schedule);
  window.addEventListener("resize", schedule);
  globalThis.__glyftixReconnect = reconcile;
  schedule();
})();
