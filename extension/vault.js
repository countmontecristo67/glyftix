// Runs only in the extension's isolated world. No storage, network or page writes.
(() => {
  if (globalThis.glyftixVault) return;
  const replies = {
    "chatgpt.com":
      ':is([data-chatgpt-assistant-response], [data-final-response], [data-turn-response]) [data-response-body], [data-message-role="assistant"], [data-assistant-markdown-root], [data-message-author-role="assistant"], [data-turn="assistant"], [data-role="assistant"], [data-testid="assistant-message"]',
    "claude.ai":
      "[data-is-streaming] .font-claude-response, .font-claude-response",
    "chat.deepseek.com":
      '.ds-markdown, [data-role="assistant"], [data-message-author-role="assistant"]',
    "gemini.google.com": "model-response",
  };
  const chatGPT = location.hostname === "chatgpt.com";
  const routes = {
    "chatgpt.com": [
      "/",
      /^\/(?:u?c\/[\w-]+|c\/local-chatgpt(?:%3A|:)[\w-]+)$/i,
      ':is([data-turn-id], [data-testid^="conversation-turn-"]) .whitespace-pre-wrap',
    ],
    "chat.deepseek.com": [
      "/",
      /^\/a\/chat\/s\/[\w-]+$/,
      ".ds-message:not(:has(.ds-markdown))",
    ],
    "claude.ai": ["/new", /^\/chat\/[\w-]+$/, '[data-testid="user-message"]'],
    "gemini.google.com": ["/app", /^\/app\/[\w-]+$/, "user-query"],
  };
  const localDocument =
    location.protocol === "chrome-extension:" &&
    location.pathname === "/documents.html";
  const [startPath, chatPath, userTurn] = localDocument
    ? [null, /^$/, "body"]
    : routes[location.hostname];
  const roleSelector = replies[location.hostname];
  const cardSelector =
    ':is(main article,[data-turn-id],[data-testid^="conversation-turn-"],[data-chatgpt-assistant-response],[data-turn-response],[data-final-response]) :is(table,[role=table],[role=grid],[data-testid*=spreadsheet],[data-testid*=table-widget])';
  const replySelector = chatGPT
    ? roleSelector +
      ', :is(main article, [data-testid^="conversation-turn-"], [data-turn-id]) .markdown, ' +
      cardSelector
    : roleSelector;
  const userSelector =
    '[data-message-role="user"], [data-user-message-bubble], [data-user-message-copy], [data-message-author-role="user"], [data-turn="user"], [data-role="user"], [data-testid="user-message"], .user-message-bubble, user-query';
  function visibleTurn(el) {
    if (el.closest?.('[hidden],[aria-hidden="true"]')) return false;
    if (el.getClientRects().length) return true;
    if (getComputedStyle(el).display !== "contents") return false;
    const range = document.createRange();
    range.selectNodeContents(el);
    return range.getClientRects().length > 0;
  }
  function replyNodes() {
    const nodes = [...document.querySelectorAll(replySelector)].filter((el) => {
      if (
        !visibleTurn(el) ||
        el.closest(userSelector + ", textarea, [contenteditable=true]")
      )
        return false;
      if (el.matches(roleSelector)) return true;
      if (chatGPT && el.matches(cardSelector)) {
        const container = el.closest(
          'article,[data-turn-id],[data-testid^="conversation-turn-"]',
        );
        return (
          !el.closest(roleSelector) &&
          (!container?.querySelector(userSelector) ||
            !!el.closest(
              "[data-chatgpt-assistant-response],[data-turn-response],[data-final-response]",
            ))
        );
      }
      // Use Markdown only inside conversation turns without an explicit author.
      const turn = el.closest(
        'article, [data-testid^="conversation-turn-"], [data-turn-id]',
      );
      return (
        !el.closest(roleSelector) &&
        !turn.querySelector(userSelector + ", " + roleSelector)
      );
    });
    const nested = new Set(
      nodes.map((el) => el.parentElement?.closest(replySelector)),
    );
    return nodes.filter((el) => !nested.has(el));
  }
  // A model switch or a fragment change does not change the conversation ID.
  function path() {
    const pathname = location.pathname.replace(/\/+$/, "") || "/";
    if (!chatGPT) return pathname;
    const conversation = pathname.match(
      /\/(u?c\/[\w-]+|c\/local-chatgpt(?:%3A|:)[\w-]+)$/i,
    );
    return conversation ? "/" + conversation[1] : pathname;
  }
  const token =
    /\[(?:PERSON|PHONE|EMAIL|ADDRESS|ORDER_ID|CONTRACT_ID|LOCATION|ORGANIZATION)_[1-9]\d{0,2}_[a-z]{12}\]/g;
  const pairs = new Map();
  const auditDevices = new Map();
  const attachments = new Map();
  let route, session, expiry, timer, cleanup, ready, transition, retry;
  let sentUntil = 0;
  let reason,
    staged = false;
  function cancelTransfer() {
    if (!staged) return;
    staged = false;
    chrome.runtime.sendMessage({ op: "cancelFirstSend" }).catch(() => {});
  }
  function clear(message) {
    cancelTransfer();
    if (pairs.size)
      reason = message || "Диалог изменился. Предыдущие замены удалены.";
    cleanup?.();
    pairs.clear();
    auditDevices.clear();
    attachments.clear();
    // Rotate the mapping table without disabling reversible masking.
    session = crypto.randomUUID();
    route = path();
    expiry = 0;
    sentUntil = 0;
    transition = null;
    clearTimeout(retry);
    clearTimeout(timer);
  }
  function newChat(route) {
    return (
      route === startPath ||
      (chatGPT && /^\/g\/[\w-]+(?:\/project)?$/.test(route))
    );
  }
  // Stage at masking time too: the site can clear the composer before
  // a keyboard or submit handler sees it, then replace the entire document.
  function stage(text) {
    if (!globalThis.chrome?.runtime?.id || !newChat(route) || route !== path())
      return;
    const keys = new Set(text.match(token));
    for (const names of attachments.values())
      for (const alias of names) keys.add(alias);
    const entries = [...pairs]
      .filter(([key]) => keys.has(key))
      .map(([k, v]) => [
        k,
        v,
        auditDevices.get(k),
        [...attachments]
          .filter(([, aliases]) => aliases.includes(k))
          .map(([name]) => name),
      ]);
    if (!entries.length) return cancelTransfer();
    staged = true;
    chrome.runtime
      .sendMessage({ op: "firstSend", entries, expiry })
      .catch(() => {});
  }
  function sent(text = "") {
    if (!session || route !== path() || !newChat(route)) return;
    if (!pairs.size) {
      sentUntil = Date.now() + 15000;
      return;
    }
    stage(text);
  }
  async function takeFirstSend() {
    const initial = session;
    const data = await chrome.runtime
      .sendMessage({ op: "takeFirstSend" })
      .catch(() => null);
    const target = path();
    if (
      !data ||
      initial !== session ||
      performance.getEntriesByType("navigation")[0]?.type === "reload" ||
      pairs.size ||
      !chatPath.test(target) ||
      data.expiry <= Date.now()
    )
      return;
    // Keep imported entries locked until the sent alias appears in a user turn.
    route = startPath;
    expiry = data.expiry;
    timer = setTimeout(expire, expiry - Date.now());
    for (const [key, value, device, files = []] of data.entries) {
      for (const name of files) {
        if (!attachments.has(name)) attachments.set(name, []);
        attachments.get(name).push(key);
      }
      pairs.set(key, value);
      auditDevices.set(key, device);
    }
    confirmFirstChat(target);
  }
  function provisional(target) {
    return chatGPT && /^\/c\/local-chatgpt(?:%3A|:)/i.test(target);
  }
  function confirmFirstChat(target) {
    // No original values can cross this boundary without a matching user turn.
    if (!pairs.size) {
      if (provisional(target)) return;
      if (sentUntil > Date.now()) route = target;
      else clear();
      return;
    }
    if (!transition)
      transition = {
        target,
        deadline: attachments.size ? expiry : Date.now() + 60000,
      };
    if (target !== transition.target || Date.now() >= transition.deadline)
      return clear(
        "Не удалось подтвердить первый диалог. Предыдущие замены удалены.",
      );
    clearTimeout(retry);
    // Signed-in ChatGPT can already show the user turn at a local URL.
    // Wait for the server ID before confirming or binding the handoff.
    if (provisional(target)) {
      retry = setTimeout(state, 200);
      return;
    }
    const turns = document.querySelectorAll(userSelector + ", " + userTurn);
    // ChatGPT sometimes puts the attachment outside the message bubble
    // and truncates its label. Require the exact random file name or an
    // exact alias from this upload in the response to the first user turn.
    const files = [...attachments.keys()];
    const echoed =
      files.length &&
      replyNodes().some((reply) =>
        [...attachments.values()].some((list) =>
          list.some((key) => reply.textContent.includes(key)),
        ),
      );

    for (const turn of turns) {
      if (
        !visibleTurn(turn) ||
        turn.closest?.(replySelector + ",[contenteditable=true],textarea,form")
      )
        continue;
      const keys = turn.textContent.match(token);
      const card =
        files.length &&
        (turn.closest(
          'article,[data-turn-id],[data-testid^="conversation-turn-"]',
        ) ||
          turn);
      const attached =
        card &&
        files.some(
          (name) =>
            card.textContent.includes(name) ||
            [...card.querySelectorAll("[title],[aria-label]")].some(
              (el) =>
                el.title === name || el.getAttribute("aria-label") === name,
            ),
        );
      if (keys?.some((key) => pairs.has(key)) || attached || echoed) {
        // Bind the short handoff to this route in case hydration replaces
        // the document just after pushState. A regular reload cannot claim it.
        if (staged)
          chrome.runtime
            .sendMessage({ op: "bindFirstSend", target })
            .catch(() => {});
        route = target;
        transition = null;
        ready?.();
        return;
      }
    }
    // Rendering, hydration and opening the popup may all race the URL change.
    retry = setTimeout(state, 200);
  }
  function expire() {
    clear("Прошло 30 минут. Предыдущие замены удалены.");
  }
  function state() {
    if (expiry && Date.now() >= expiry) expire();
    const target = path();
    if (transition && target !== transition.target) {
      // A provisional URL can be replaced before the first turn mounts.
      // Keep restoration locked and do not extend the confirmation deadline.
      if (
        chatPath.test(target) &&
        (!attachments.size || provisional(transition.target))
      )
        transition.target = target;
      else clear();
    }
    if (session && route !== target) {
      if (newChat(route) && chatPath.test(target)) confirmFirstChat(target);
      else clear();
    }
    return {
      session,
      count: transition ? 0 : pairs.size,
      pending: !!transition,
      reason,
    };
  }
  clear();
  if (!localDocument && globalThis.chrome?.runtime?.id) takeFirstSend();
  function scanOptions() {
    const { session, pending } = state();
    return session && !pending
      ? { reversible: true, aliases: [...pairs.keys()] }
      : {};
  }
  function planMask(id, text, result, batch) {
    if (
      !id ||
      id !== state().session ||
      transition ||
      !result.ranges?.length ||
      result.action === "BLOCK"
    )
      return null;
    const source = Array.from(text); // Python offsets count Unicode code points.
    const pending = new Map(batch?.pending ?? pairs);
    let cursor = 0,
      masked = "",
      baseline = "";
    for (const [a, b, kind] of result.ranges) {
      if (a < cursor || a >= b || b > source.length) return null;
      const prefix = source.slice(cursor, a).join("");
      const value = source.slice(a, b).join("");
      let key = [...pending].find(
        ([k, v]) =>
          (!pairs.has(k) || auditDevices.get(k) === result.auditDevice) &&
          v === value &&
          k.startsWith("[" + kind + "_"),
      )?.[0];
      if (!key) {
        if (pending.size >= 100) return null;
        const num =
          1 +
          [...pending.keys()].filter((k) => k.startsWith("[" + kind + "_"))
            .length;
        const random = Array.from(
          crypto.getRandomValues(new Uint8Array(12)),
          (n) => String.fromCharCode(97 + (n % 26)),
        ).join("");
        key = "[" + kind + "_" + num + "_" + random + "]";
        pending.set(key, value);
      }
      masked += prefix + key;
      baseline += prefix + "[" + kind + "]";
      cursor = b;
    }
    const tail = source.slice(cursor).join("");
    if (
      baseline + tail !== result.masked ||
      masked.length + tail.length > 12000 ||
      [...pending.values()].reduce((sum, v) => sum + v.length, 0) > 12000
    )
      return null;
    const previousSize = batch?.size ?? pairs.size;
    if (batch) {
      batch.pending = pending;
      batch.size = previousSize;
    }
    return {
      text: masked + tail,
      commit() {
        if (id !== state().session || transition || pairs.size !== previousSize)
          return null;
        if (!pairs.size) {
          const ttl = 30 * 60 * 1000;
          expiry = Date.now() + ttl;
          reason = undefined;
          timer = setTimeout(expire, ttl);
        }
        for (const [key, value] of pending) {
          if (!pairs.has(key)) auditDevices.set(key, result.auditDevice);
          pairs.set(key, value);
        }
        stage(masked + tail);
        ready?.();
        return masked + tail;
      },
    };
  }
  function mask(id, text, result) {
    return planMask(id, text, result)?.commit() ?? null;
  }
  function planImage(id, scan, batch) {
    if (!scan.fields?.length) return null;
    let text = "",
      masked = "",
      offset = 0;
    const ranges = [];
    for (const { kind, value } of scan.fields) {
      const end = offset + Array.from(value).length;
      ranges.push([offset, end, kind]);
      text += value + "\n";
      masked += "[" + kind + "]\n";
      offset = end + 1;
    }
    const plan = planMask(
      id,
      text,
      {
        ranges,
        masked,
        action: "MASK",
        auditDevice: scan.auditDevice,
      },
      batch,
    );
    if (!plan) return null;
    const aliases = plan.text.match(token) || [];
    if (aliases.length !== ranges.length) return null;
    return { aliases, commit: plan.commit };
  }
  function restore(id, input, allowed) {
    if (!id || id !== state().session)
      return { error: "Сеанс завершён или диалог изменился." };
    if (transition) return { error: "Ожидаю первую реплику нового диалога." };
    if (!pairs.size)
      return {
        error:
          reason ||
          "В этом сеансе нет сохранённых замен. Старые метки восстановить нельзя.",
      };
    let text = input;
    if (text === undefined) {
      const reply = replyNodes()
        .reverse()
        .find((el) => el.textContent.trim());
      text = reply?.innerText || reply?.textContent;
    }
    if (!text?.trim())
      return {
        error:
          "Не удалось прочитать ответ на странице. Вставьте ответ вручную.",
      };
    if (text.length > 50000)
      return { error: "Выберите фрагмент до 50 000 символов." };
    let count = 0,
      unknown = 0,
      size = text.length;
    const restored = text.replace(token, (key) => {
      if (allowed && !allowed.has(key)) return key;
      const value = pairs.get(key);
      if (!value) {
        unknown++;
        return key;
      }
      if ((size += value.length) > 100000) return key;
      count++;
      return value;
    });
    if (size > 100000)
      return { error: "Слишком длинный ответ. Вставьте его по частям." };
    return count
      ? { restored, count, unknown }
      : {
          error: unknown
            ? "Метки не совпадают с заменами этого сеанса. Проверьте вкладку и диалог."
            : "В тексте нет целых меток glyftix. Скопируйте их вместе со скобками.",
        };
  }
  window.addEventListener("pagehide", () => {
    staged = false; // Let the next document consume the one-shot transfer.
    clear("Страница была закрыта. Замены удалены.");
  });
  window.addEventListener("popstate", state);
  window.navigation?.addEventListener("currententrychange", state);
  globalThis.glyftixVault = {
    replySelector,
    replyNodes,
    userSelector,
    state,
    sent,
    onReady(fn) {
      ready = fn;
    },
    onClear(fn) {
      cleanup = fn;
    },
    clear,
    auditDevice(key) {
      return auditDevices.get(key);
    },
    downloadKeys() {
      const current = state();
      if (!current.pending) return [...pairs.keys()];
      return [...new Set([...attachments.values()].flat())];
    },
    confirmDownload(id, keys) {
      const current = state();
      if (
        current.session !== id ||
        !keys.length ||
        keys.some((k) => !pairs.has(k))
      )
        return false;
      if (current.pending) {
        const valid = new Set([...attachments.values()].flat());
        if (
          transition.target !== path() ||
          provisional(path()) ||
          keys.some((k) => !valid.has(k))
        )
          return false;
        route = transition.target;
        transition = null;
        clearTimeout(retry);
        ready?.();
      }
      return true;
    },
    attachment(name, aliases) {
      if (!newChat(route)) return;
      if (attachments.size >= 20)
        attachments.delete(attachments.keys().next().value);
      attachments.set(name, aliases);
      stage("");
    },
    scanOptions,
    planImage,
    planMask,
    mask,
    restore,
  };
})();
