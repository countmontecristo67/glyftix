// Display exact aliases in assistant replies without exposing their values to the site.
(() => {
  if (!globalThis.glyftixVault || globalThis.glyftixInline) return;
  const vault = globalThis.glyftixVault;
  const selector = vault.replySelector;
  const skip =
    vault.userSelector +
    ",[hidden],[aria-hidden=true],[contenteditable=true],textarea,button,script,style,[data-glyftix-word]";
  const url = chrome.runtime.getURL("word.html");
  const origin = chrome.runtime.getURL("").slice(0, -1);
  const rendered = new Map();
  const maxDisplays = 150;
  const maxFrames = 40;
  let timer;
  // Record only completed displays. Ignore repeat sizing events and React redraws.
  let logged = new WeakMap();
  function displayed(host, entry) {
    if (entry.shown) return;
    entry.shown = true;
    globalThis.glyftixAnimate?.("restored");
    const auditDevice = vault.auditDevice(entry.key);
    if (!auditDevice) return;
    const reply = host.closest(selector);
    if (!reply) return;
    let group = logged.get(reply);
    if (!group || group.auditDevice !== auditDevice) {
      group = { auditDevice, counts: new Map(), kinds: [] };
      logged.set(reply, group);
    }
    const count = [...rendered].filter(
      ([el, e]) =>
        e.shown && e.key === entry.key && el.closest(selector) === reply,
    ).length;
    if ((group.counts.get(entry.key) || 0) >= count) return;
    group.counts.set(entry.key, count);
    group.kinds.push(entry.key.match(/^\[([A-Z_]+)_\d/)[1]);
    if (group.kinds.length === 1)
      setTimeout(() => {
        while (group.kinds.length) {
          const kinds = group.kinds.splice(0, 40);
          chrome.runtime
            .sendMessage({ op: "restored", kinds, auditDevice })
            .catch(() => {});
        }
      }, 250);
  }
  function remove(host) {
    const entry = rendered.get(host);
    clearTimeout(entry.fallback);
    entry.resize?.disconnect();
    entry.port?.close();
    rendered.delete(host);
    if (host.parentNode) host.replaceWith(...host.childNodes);
  }
  function reset() {
    logged = new WeakMap();
    clearTimeout(timer);
    timer = null;
    for (const host of rendered.keys()) remove(host);
  }
  // Only resolve complete, displayed aliases of this reply at the clipboard
  // boundary. Never put the originals in a page node or in the selection.
  function copyText(reply, text, range) {
    const { session } = vault.state();
    if (!session || !text || text.length > 50000) return;
    const allowed = new Set();
    for (const [host, entry] of rendered) {
      if (
        entry.session === session &&
        entry.shown &&
        reply.contains(host) &&
        host.textContent === entry.key &&
        host.getClientRects().length &&
        (!range || range.intersectsNode(host))
      )
        allowed.add(entry.key);
    }
    if (!allowed.size) return;
    return vault.restore(session, text, allowed).restored;
  }
  window.addEventListener(
    "copy",
    (e) => {
      if (
        !e.isTrusted ||
        !e.clipboardData ||
        !rendered.size ||
        document.activeElement?.closest("input,textarea,[contenteditable=true]")
      )
        return;
      const selection = window.getSelection();
      if (!selection || selection.isCollapsed) return;
      const range = selection.getRangeAt(0);
      const reply = vault
        .replyNodes()
        .find((el) => el.contains(range.commonAncestorContainer));
      if (!reply) return;
      const output = copyText(reply, selection.toString(), range);
      if (!output) return;
      e.stopImmediatePropagation();
      e.preventDefault();
      e.clipboardData.setData("text/plain", output);
    },
    true,
  );

  // Serialize only visible message content. Do not copy page attributes, URLs,
  // controls, hidden aliases or the extension's embedded frames.
  function formattedReply(reply) {
    const doc = document.implementation.createHTMLDocument("");
    const tags = new Set(
      "p br hr h1 h2 h3 h4 h5 h6 strong b i em u s del sub sup mark blockquote pre code ol ul li table thead tbody tfoot tr th td caption".split(
        " ",
      ),
    );
    const session = vault.state().session;
    let remaining = 100000;
    function append(node, parent) {
      if (remaining < 0) return;
      if (node.nodeType === Node.TEXT_NODE) {
        remaining -= node.length;
        parent.append(node.data);
        return;
      }
      if (
        node.nodeType !== Node.ELEMENT_NODE ||
        node.matches(
          "button,textarea,select,input,script,style,svg,iframe,canvas,[hidden],[aria-hidden=true],[role=button]," +
            vault.userSelector,
        ) ||
        getComputedStyle(node).display === "none" ||
        getComputedStyle(node).visibility === "hidden"
      )
        return;
      const entry = rendered.get(node);
      if (entry) {
        const value =
          entry.shown &&
          entry.session === session &&
          node.textContent === entry.key &&
          node.getClientRects().length &&
          vault.restore(session, entry.key).restored;
        const text = value || node.textContent;
        remaining -= text.length;
        parent.append(text);
        return;
      }
      const tag = node.localName;
      if (
        tags.has(tag) ||
        (tag === "div" && !node.querySelector("p,div,table,ul,ol,pre"))
      ) {
        const el = doc.createElement(tag);
        if (tag === "table") el.style.borderCollapse = "collapse";
        if (tag === "td" || tag === "th") {
          el.style.cssText =
            "font-size:11pt;padding:4pt 6pt;border:1px solid #aaa;vertical-align:top";
          if (node.colSpan > 1) el.colSpan = node.colSpan;
          if (node.rowSpan > 1) el.rowSpan = node.rowSpan;
        }
        if (tag === "ol" && node.hasAttribute("start")) el.start = node.start;
        parent.append(el);
        parent = el;
      }
      for (const child of node.childNodes) append(child, parent);
    }
    for (const child of reply.childNodes) append(child, doc.body);
    return remaining >= 0 ? doc.body.innerHTML : "";
  }

  function copyTarget(target) {
    const button = target.closest?.('button,[role="button"]');
    if (
      !button ||
      button.closest(
        vault.userSelector + ",pre,code,table,form,[contenteditable=true]",
      )
    )
      return;
    const label =
      button.getAttribute("aria-label") ||
      button.title ||
      button.getAttribute("data-tooltip") ||
      button.innerText;
    if (
      !button.matches(
        '[data-testid="copy-turn-action"],[data-testid="copy-response-button"],[data-testid="copy-turn-action-button"],[data-copy-response],[data-copy-turn]',
      ) &&
      !/^(?:copy|копировать|скопировать)(?: (?:response|answer|ответ|сообщение))?$/i.test(
        label?.trim(),
      )
    )
      return;
    const replies = vault.replyNodes();
    // In the newer UI the toolbar can be a sibling of the response.
    for (
      let box = button.parentElement;
      box && !box.matches("main,body,html");
      box = box.parentElement
    ) {
      const matches = replies.filter((el) => box.contains(el));
      if (matches.length > 1) return;
      if (matches.length) return matches[0];
      if (
        box.matches(
          'article,[data-turn-id],[data-testid^="conversation-turn-"],[data-message-role]',
        )
      )
        return;
    }
  }

  async function writeReply(text, html) {
    if (html && window.ClipboardItem && navigator.clipboard.write) {
      try {
        await navigator.clipboard.write([
          new ClipboardItem({
            "text/plain": new Blob([text], { type: "text/plain" }),
            "text/html": new Blob([html], { type: "text/html" }),
          }),
        ]);
        return "Скопировано с заменами и форматированием";
      } catch {
        // A browser can allow text writes while refusing rich clipboard data.
      }
    }
    await navigator.clipboard.writeText(text);
    return "Скопировано с заменами без форматирования";
  }
  // ChatGPT's copy action writes its own Markdown without a DOM copy event.
  if (location.hostname === "chatgpt.com")
    window.addEventListener(
      "click",
      (e) => {
        if (!e.isTrusted || !rendered.size || !navigator.clipboard) return;
        const reply = copyTarget(e.target);
        if (!reply) return;
        const output = copyText(reply, reply.innerText);
        if (!output) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        writeReply(output, formattedReply(reply)).then(feedback, () =>
          feedback("Выделите ответ и нажмите Ctrl+C"),
        );
        function feedback(message) {
          const note = document.createElement("span");
          note.textContent = message;
          note.setAttribute("role", "status");
          note.style.cssText =
            "position:fixed;bottom:5rem;left:50%;transform:translateX(-50%);z-index:2147483647;background:#252640;color:white;padding:8px 14px;border-radius:12px;pointer-events:none";
          document.body.append(note);
          setTimeout(() => note.remove(), 1800);
        }
      },
      true,
    );
  function word(key, session) {
    const host = document.createElement("span");
    host.setAttribute("data-glyftix-word", "");
    host.textContent = key;
    host.addEventListener("dblclick", (e) => {
      if (!e.isTrusted || !rendered.has(host)) return;
      e.preventDefault();
      window.getSelection().selectAllChildren(host);
    });
    const root = host.attachShadow({ mode: "closed" });
    const fallback = document.createElement("slot");
    const frame = document.createElement("iframe");
    // Keep the frame and word.html on the same scheme so Chrome composites
    // transparently. The text color comes from the surrounding reply.
    frame.style.cssText =
      "display:inline-block;color-scheme:only light;background:transparent;border:0;vertical-align:middle;transform:translateY(-0.1em);max-width:100%;width:1px;height:1px;opacity:0;position:absolute;pointer-events:none;";
    frame.tabIndex = -1;
    frame.title = "glyftix";
    const entry = { session, key };
    rendered.set(host, entry);
    function setFont() {
      if (host.closest("td,th")) {
        host.style.fontSize = "max(1em, 14px)";
        host.style.lineHeight = "1.35";
      }
    }
    function reveal() {
      host.style.cssText =
        "position:relative;display:inline-block;max-width:100%;user-select:all;cursor:text";
      setFont();
      fallback.style.cssText =
        "display:block;position:absolute;inset:0;overflow:hidden;color:transparent;white-space:nowrap;user-select:all;z-index:1;";
      displayed(host, entry);
    }
    // A site may block extension frames. Draw inside the closed shadow tree
    // without putting the original text into page text, attributes or styles.
    const useCanvas = rendered.size > maxFrames;
    entry.fallback = setTimeout(
      () => {
        if (entry.shown || !host.isConnected || !rendered.has(host)) return;
        const value = vault.restore(session, key).restored;
        if (!value) return;
        setFont();
        const style = getComputedStyle(host);
        const canvas = document.createElement("canvas");
        const ctx = canvas.getContext("2d");
        if (!ctx) return;
        const font =
          style.fontStyle +
          " " +
          style.fontWeight +
          " " +
          style.fontSize +
          " " +
          style.fontFamily;
        ctx.font = font;
        const width = Math.ceil(ctx.measureText(value).width) + 2;
        const line = Math.ceil(
          Math.max(
            parseFloat(style.lineHeight) || 0,
            parseFloat(style.fontSize) * 1.25,
          ),
        );
        if (width > 8000 || line > 256) return;
        canvas.style.cssText =
          "vertical-align:middle;pointer-events:none;max-width:100%;width:" +
          width +
          "px";
        entry.color = style.color;
        // Narrow cells need line wrapping, not a scaled-down bitmap.
        entry.repaint = (color) => {
          const current = vault.restore(session, key).restored;
          if (!current) return;
          const available = Math.max(
            1,
            Math.min(width, canvas.clientWidth || width),
          );
          ctx.font = font;
          const lines = [""];
          for (const ch of current) {
            const index = lines.length - 1;
            if (
              lines[index] &&
              ctx.measureText(lines[index] + ch).width > available - 2
            )
              lines.push(ch);
            else lines[index] += ch;
          }
          const height = line * lines.length;
          if (height > 8000 || available * height > 4000000) {
            remove(host);
            return;
          }
          canvas.width = available * 2;
          canvas.height = height * 2;
          canvas.style.height = height + "px";
          ctx.scale(2, 2);
          ctx.font = font;
          ctx.fillStyle = color;
          ctx.textBaseline = "middle";
          lines.forEach((text, i) => ctx.fillText(text, 1, line * (i + 0.5)));
        };
        entry.port?.close();
        if (useCanvas) root.append(canvas);
        else frame.replaceWith(canvas);
        reveal();
        let lastWidth = canvas.clientWidth;
        entry.resize = new ResizeObserver(() => {
          if (lastWidth === canvas.clientWidth || !rendered.has(host)) return;
          lastWidth = canvas.clientWidth;
          entry.repaint(entry.color);
        });
        entry.resize.observe(canvas);
        entry.repaint(entry.color);
      },
      useCanvas ? 0 : 1500,
    );
    frame.onload = () => {
      if (!host.isConnected || !rendered.has(host)) return;
      const { port1, port2 } = new MessageChannel();
      entry.port?.close();
      entry.port = port1;
      port1.onmessage = ({ data }) => {
        if (
          !rendered.has(host) ||
          !host.isConnected ||
          vault.state().session !== session
        )
          return;
        if (data === "ready") {
          const value = vault.restore(session, key).restored;
          if (!value) return;
          setFont();
          const s = getComputedStyle(host);
          entry.color = s.color;

          port1.postMessage({
            value,
            color: s.color,
            size: s.fontSize,
            line: s.lineHeight,
            weight: s.fontWeight,
            style: s.fontStyle,
          });
          return;
        }
        if (
          !Number.isFinite(data.width) ||
          !Number.isFinite(data.height) ||
          !data.width ||
          !data.height
        )
          return;
        clearTimeout(entry.fallback);
        frame.style.width = data.width + 1 + "px";
        frame.style.height = data.height + "px";
        frame.style.opacity = "1";
        frame.style.position = "static";
        reveal();
      };
      if (useCanvas) return;
      frame.contentWindow.postMessage("glyftix-word", origin, [port2]);
    };
    if (!useCanvas) frame.src = url;
    root.append(fallback);
    if (!useCanvas) root.append(frame);
    return host;
  }
  function render() {
    const { session, count } = vault.state();
    if (!session) return reset();
    for (const [host, entry] of rendered) {
      if (
        !host.isConnected ||
        !host.closest(selector) ||
        host.textContent !== entry.key ||
        entry.session !== session
      ) {
        remove(host);
        continue;
      }
      if (entry.shown) {
        const color = getComputedStyle(host).color;
        if (entry.color !== color) {
          entry.color = color;
          if (entry.repaint) entry.repaint(color);
          else entry.port?.postMessage({ color });
        }
      }
    }
    if (
      !count ||
      [...document.querySelectorAll('[data-testid="stop-button"]')].some(
        (el) =>
          el.getClientRects().length &&
          !el.closest("[hidden],[aria-hidden=true]"),
      )
    )
      return;
    const keys = new Set(vault.scanOptions().aliases);
    for (const reply of vault.replyNodes().reverse()) {
      if (
        reply.closest('[data-is-streaming="true"]') ||
        reply.querySelector('[aria-busy="true"]')
      )
        continue;
      if (!reply.textContent.includes("[")) continue;
      replaceAliases(reply, keys, session);
      if (rendered.size >= maxDisplays) return;
    }
  }
  // Match across adjacent formatting spans, never across blocks or controls.
  function replaceAliases(reply, keys, session) {
    const ranges = [];
    let text = "",
      parts = [];
    function flush() {
      let i = 0;
      for (const match of text.matchAll(/\[[A-Z_]+_\d{1,3}_[a-z]{12}\]/g)) {
        const key = match[0];
        if (!keys.has(key)) continue;
        if (rendered.size + ranges.length >= maxDisplays) break;
        const end = match.index + key.length;
        while (parts[i].end <= match.index) i++;
        const first = parts[i];
        while (parts[i].end < end) i++;
        const last = parts[i];
        const range = document.createRange();
        range.setStart(first.node, match.index - first.start);
        range.setEnd(last.node, end - last.start);
        ranges.push({ range, key });
      }
      parts = [];
      text = "";
    }
    function collect(parent) {
      for (const node of parent.childNodes) {
        if (node.nodeType === Node.TEXT_NODE) {
          const start = text.length;
          text += node.data;
          parts.push({ node, start, end: text.length });
        } else if (node.nodeType === Node.ELEMENT_NODE) {
          if (node.matches(skip + ",iframe,svg,canvas,select")) flush();
          else if (node.matches("span,strong,b,i,em,mark,code,wbr"))
            collect(node);
          else {
            flush();
            collect(node);
            flush();
          }
        }
      }
    }
    if (reply.closest(skip)) return;
    collect(reply);
    flush();
    for (const { range, key } of ranges.reverse()) {
      if (range.toString() !== key) continue;
      range.deleteContents();
      range.insertNode(word(key, session));
    }
  }
  function schedule() {
    if (timer) return;
    timer = setTimeout(() => {
      timer = null;
      render();
    }, 450);
  }
  const observer = new MutationObserver((records) => {
    if (
      records.some(
        (r) =>
          (r.type === "attributes" &&
            (r.target === document.documentElement ||
              r.target === document.body)) ||
          (r.attributeName === "data-testid" && r.oldValue === "stop-button") ||
          r.target.matches?.('[data-testid="stop-button"]') ||
          (r.type === "attributes" &&
            r.target.matches?.(
              "[data-turn-response],[data-final-response],[data-chatgpt-assistant-response]",
            )) ||
          r.target.parentElement?.closest(selector) ||
          r.target.closest?.(selector) ||
          [...r.addedNodes, ...r.removedNodes].some(
            (n) =>
              n.nodeType === 1 &&
              (n.matches(selector + ', [data-testid="stop-button"]') ||
                n.querySelector(
                  selector +
                    ', [data-testid="stop-button"], [data-glyftix-word]',
                )),
          ),
      )
    )
      schedule();
  });
  observer.observe(document, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
    attributeOldValue: true,
    attributeFilter: [
      "style",
      "class",
      "data-theme",
      "data-color-mode",
      "data-is-streaming",
      "data-message-author-role",
      "data-message-role",
      "data-assistant-markdown-root",
      "data-chatgpt-assistant-response",
      "data-final-response",
      "data-turn-response",
      "data-response-body",
      "data-message-complete",
      "aria-busy",
      "data-turn",
      "data-turn-id",
      "data-testid",
      "data-role",
      "hidden",
      "aria-hidden",
    ],
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener(
    "change",
    schedule,
  );
  vault.onReady(schedule);
  vault.onClear(reset);
  schedule();
  globalThis.glyftixInline = true;
})();
