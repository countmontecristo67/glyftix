// ChatGPT spreadsheets and image attachments on supported sites. Do not expose the selected File to
// downstream event listeners while the native scanner is working.
(() => {
  if (globalThis.glyftixUploads) return;
  const vault = globalThis.glyftixVault;
  const mime = {
    xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    csv: "text/csv",
    tsv: "text/tab-separated-values",
  };
  const replay = new WeakSet();
  const cleared = new WeakSet();
  let pending = false;
  let notice;
  function show(text, error = false) {
    notice?.remove();
    notice = document.createElement("div");
    notice.setAttribute("role", "status");
    notice.setAttribute("data-glyftix-upload", error ? "error" : "info");
    notice.style.cssText =
      "position:fixed;bottom:174px;right:16px;z-index:2147483647;max-width:min(310px,85vw);padding:14px 18px;border:1px solid #dadcf5;border-radius:16px;box-shadow:0 6px 28px #15163830;background:white;font:14px/1.5 system-ui;color:" +
      (error ? "#a12145" : "#393480");
    notice.textContent = "glyftix · " + text;
    document.documentElement.append(notice);
    const el = notice;
    setTimeout(() => el.remove(), error ? 12000 : 6000);
  }
  function stop(e) {
    e.stopImmediatePropagation();
    e.preventDefault();
  }
  globalThis.glyftixUploads = { busy: () => pending };
  async function send(message) {
    const r = await chrome.runtime.sendMessage(message);
    if (!r || r.error) throw Error(r?.error);
    return r;
  }
  const shape = (text) =>
    text
      .split("\n")
      .map((row) => row.split("\t").length)
      .join(",");
  function encodeFile(file) {
    return new Promise((ok, fail) => {
      const reader = new FileReader();
      reader.onload = () => ok(reader.result.split(",")[1]);
      reader.onerror = () => fail(Error("Файл недоступен."));
      reader.readAsDataURL(file);
    });
  }
  function imageFile(file) {
    return (
      file.type.startsWith("image/") ||
      /\.(png|jpe?g|webp|gif|bmp|heic|avif|svg)$/i.test(file.name)
    );
  }
  // Only the sanitized PNG and random aliases are painted into the upload.
  async function labelImage(blob, fields, aliases) {
    const bitmap = await createImageBitmap(blob);
    try {
      const lines = [];
      const stamps = [];
      for (const [i, key] of aliases.entries()) {
        const [x, y, right, bottom] = fields[i].box;
        const w = right - x,
          h = bottom - y;
        const size = Math.min(
          24,
          Math.floor(h * 0.8),
          Math.floor((w - 6) / (key.length * 0.64)),
        );
        if (size >= 16) {
          stamps.push({ x, y, w, h, size, label: key });
        } else {
          let n = lines.indexOf(key);
          if (n < 0) n = lines.push(key) - 1;
          stamps.push({
            x,
            y,
            w,
            h,
            size: Math.min(18, h),
            label: String(n + 1),
          });
        }
      }
      const width = lines.length ? Math.max(bitmap.width, 540) : bitmap.width;
      const height =
        bitmap.height + (lines.length ? 52 + lines.length * 35 : 0);
      if (width * height > 16000000)
        throw Error("Для меток слишком мало места. Обрежьте изображение.");
      const surface = new OffscreenCanvas(width, height);
      const ctx = surface.getContext("2d");
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, width, height);
      ctx.drawImage(bitmap, 0, 0);
      ctx.textBaseline = "middle";
      ctx.textAlign = "center";
      for (const { x, y, w, h, size, label } of stamps) {
        ctx.fillStyle = "#292452";
        ctx.fillRect(x, y, w, h);
        ctx.fillStyle = "white";
        ctx.font = "bold " + size + "px monospace";
        ctx.fillText(label, x + w / 2, y + h / 2, w);
      }
      if (lines.length) {
        ctx.textAlign = "left";
        ctx.fillStyle = "#292452";
        ctx.fillRect(0, bitmap.height, width, 40);
        ctx.fillStyle = "white";
        ctx.font = "bold 18px sans-serif";
        ctx.fillText(
          "glyftix  /  Use exact labels in your reply",
          16,
          bitmap.height + 20,
        );
        for (const [i, key] of lines.entries()) {
          const y = bitmap.height + 46 + i * 35;
          ctx.fillStyle = i % 2 ? "#f1f0fa" : "white";
          ctx.fillRect(0, y, width, 35);
          ctx.fillStyle = "#292452";
          ctx.font = "bold 21px monospace";
          ctx.fillText(String(i + 1), 14, y + 17);
          ctx.fillText(key, 66, y + 17, width - 80);
        }
      }
      const png = await surface.convertToBlob({ type: "image/png" });
      if (png.size > 4194304)
        throw Error("Копия с метками больше 4 МиБ. Обрежьте изображение.");
      return { png, lines };
    } finally {
      bitmap.close();
    }
  }
  async function approve(copy, count, plan, position) {
    const reversible = plan?.aliases.length;
    const bitmap = await createImageBitmap(copy);
    const dialog = document.createElement("dialog");
    dialog.setAttribute("data-glyftix-vision", "");
    dialog.style.cssText =
      "padding:0;border:0;border-radius:20px;max-width:94vw;background:white;color:#21223d;box-shadow:0 12px 60px #12113444";
    const host = document.createElement("div");
    dialog.append(host);
    const root = host.attachShadow({ mode: "closed" });
    root.innerHTML = `<style>
    section{font:14px/1.5 system-ui;color:#252446;padding:22px;width:min(620px,80vw)}
    header,footer{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
    b{font-size:19px;color:#514bc1}
    div{overflow:auto;max-height:52vh;background:#eeeefa;border:1px solid #ddddee;border-radius:10px}
    canvas{display:block;width:100%;cursor:zoom-in}
    canvas.zoom{width:auto;cursor:zoom-out}
    button{font:inherit;font-weight:600;cursor:pointer;background:#eeeefa;color:#393663;border:0;border-radius:10px;padding:10px 16px}
    button:last-child{background:#554ec9;color:white}
    </style><section><header><b>glyftix Vision</b><span></span></header>
    <p>Проверьте копию перед загрузкой. OCR может пропустить текст, лица и QR-коды. Нажмите на изображение для увеличения.</p>
    <div><canvas></canvas></div><p>${reversible ? "Полей с метками · " + reversible + ". Попросите модель вернуть полные метки в квадратных скобках. В ответе появится распознанный текст. Поля без меток останутся скрыты." : "Обратимых меток нет. Закрашенные данные останутся скрыты."}</p>
    <footer><button autofocus>Отмена</button><button id="guide" hidden>Скопировать инструкцию</button><button>Прикрепить копию</button></footer></section>`;
    if (position) root.querySelector("b").textContent += " · " + position;
    root.querySelector("span").textContent = count
      ? "Совпадений скрыто · " + count
      : "Совпадений не найдено";
    const canvas = root.querySelector("canvas");
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    canvas.getContext("2d").drawImage(bitmap, 0, 0);
    bitmap.close();
    canvas.onclick = () => canvas.classList.toggle("zoom");
    document.documentElement.append(dialog);
    const isolate = (e) => {
      if (e.composedPath().includes(dialog)) e.stopImmediatePropagation();
    };
    window.addEventListener("keydown", isolate, true);
    try {
      return await new Promise((resolve) => {
        const timer = setTimeout(() => finish(false), 90000);
        function finish(value) {
          clearTimeout(timer);
          resolve(value);
        }
        dialog.onclose = () => finish(false);
        const [cancel, guide, accept] = root.querySelectorAll("button");
        if (reversible) {
          guide.hidden = false;
          guide.onclick = async (e) => {
            if (!e.isTrusted) return;
            const labels = [...new Set([...plan.lines, ...plan.aliases])].map(
              (key, i) => (i < plan.lines.length ? i + 1 + " → " + key : key),
            );
            try {
              await navigator.clipboard.writeText(
                "В ответе используй полные метки с изображения без изменений. Для пронумерованных полей подставь соответствующие метки.\n" +
                  labels.join("\n"),
              );
              guide.textContent = "Инструкция скопирована";
            } catch {
              guide.textContent = "Нет доступа к буферу";
            }
          };
        }
        cancel.onclick = () => finish(false);
        accept.onclick = (e) =>
          finish(e.isTrusted && dialog.open && dialog.isConnected);
        dialog.showModal();
      });
    } finally {
      window.removeEventListener("keydown", isolate, true);
      dialog.close();
      dialog.remove();
    }
  }
  async function prepare(file, session, batch, position) {
    const kind = file.name.split(".").pop().toLowerCase();
    if (!imageFile(file) && !Object.hasOwn(mime, kind))
      throw Error("Сохраните таблицу в XLSX, CSV или TSV.");
    if (!file.size || file.size > 4194304)
      throw Error("Нужен непустой файл до 4 МБ.");
    const encoded = await encodeFile(file);
    if (imageFile(file)) {
      const scan = await send({ op: "vision", encoded, reversible: true });
      const bytes = Uint8Array.from(atob(scan.encoded), (c) => c.charCodeAt(0));
      const plan = vault.planImage(session, scan, batch);
      if (scan.fields?.length && !plan)
        throw Error(
          "Не удалось создать метки. Проверьте сеанс или уменьшите число полей.",
        );
      const blob = new Blob([bytes], { type: "image/png" });
      let labeled = blob;
      if (plan) {
        const { png, lines } = await labelImage(
          blob,
          scan.fields,
          plan.aliases,
        );
        labeled = png;
        plan.lines = lines;
      }
      delete scan.fields;
      const copy = new File(
        [labeled],
        "glyftix-" + crypto.randomUUID() + ".png",
        { type: "image/png" },
      );
      if (!(await approve(copy, scan.count, plan, position)))
        throw Error("Загрузка отменена.");
      return { copy, aliases: plan?.aliases || [], scan, plan };
    }
    const { text, delimiter } = await send({ op: "read-table", kind, encoded });
    const scan = await send({
      op: "scan",
      text,
      reversible: true,
      table: true,
    });
    if (scan.action === "BLOCK") throw Error("Загрузка запрещена политикой.");
    const plan = scan.count ? vault.planMask(session, text, scan, batch) : null;
    const clean = scan.count ? (plan?.text ?? scan.masked) : text;
    if (!clean || shape(text) !== shape(clean))
      throw Error(
        "Замена затрагивает границы ячеек. Проверьте таблицу вручную.",
      );
    const aliases = [
      ...(batch.pending?.keys() ?? vault.scanOptions().aliases ?? []),
    ].filter((k) => clean.includes(k) && !text.includes(k));
    const check = await send({ op: "scan", text: clean, aliases, table: true });
    if (
      check.action !== "ALLOW" ||
      check.count !== 0 ||
      scan.version !== check.version ||
      scan.auditDevice !== check.auditDevice
    )
      throw Error("Таблица не прошла повторную проверку.");
    const data = await send({
      op: "write-table",
      text: clean,
      kind,
      delimiter,
    });
    const bytes = Uint8Array.from(atob(data.encoded), (c) => c.charCodeAt(0));
    const name = "glyftix-" + crypto.randomUUID() + "." + kind;
    return {
      copy: new File([bytes], name, { type: mime[kind] }),
      aliases,
      scan,
      plan,
    };
  }
  function dispatch(target, event) {
    replay.add(event);
    target.dispatchEvent(event);
  }
  async function replace(files, target, drop, paste) {
    if (pending) return show("Дождитесь проверки предыдущего файла.", true);
    if (!files.length || files.length > 10)
      return show("За один раз можно выбрать до 10 файлов.", true);
    if (files.length > 1 && !drop && !paste && !target.multiple)
      return show("Поле сайта принимает только один файл.", true);
    if (
      (paste || location.hostname !== "chatgpt.com") &&
      !files.every(imageFile)
    )
      return show("Здесь можно прикрепить только изображения.", true);
    pending = true;
    const { session } = vault.state();
    const path = location.pathname;
    const multi = files.length > 1;
    const batch = {};
    let position = "";
    const checkChat = () => {
      if (
        !target.isConnected ||
        path !== location.pathname ||
        vault.state().session !== session
      )
        throw Error("Диалог изменился. Выберите файлы заново.");
    };
    try {
      const prepared = [];
      for (const [i, file] of files.entries()) {
        position = multi ? i + 1 + " из " + files.length : "";
        checkChat();
        show(
          (multi ? position + " · " : "") +
            (imageFile(file)
              ? "Vision распознаёт текст на этом компьютере…"
              : "Проверяю таблицу на этом компьютере…"),
        );
        globalThis.glyftixAnimate?.(
          "file",
          imageFile(file) ? "vision" : "document",
        );
        const item = await prepare(file, session, batch, position);
        delete item.scan.encoded;
        prepared.push(item);
      }
      const state = await send({ op: "status" });
      checkChat();
      if (
        prepared.some(
          ({ scan }) =>
            scan.version !== state.version ||
            scan.auditDevice !== state.auditDevice,
        )
      )
        throw Error("Политика изменилась. Выберите файлы заново.");
      const transfer = new DataTransfer();
      for (const { copy } of prepared) transfer.items.add(copy);
      if (transfer.files.length !== files.length)
        throw Error("Не удалось собрать все копии.");
      // Each plan includes the prior files. Publish only after every check.
      const last = prepared.findLast((item) => item.plan);
      if (last && !last.plan.commit())
        throw Error("Сеанс изменился. Прикрепите файлы заново.");
      for (const { copy, aliases } of prepared)
        if (aliases.length) vault.attachment(copy.name, aliases);
      if (paste) {
        dispatch(
          target,
          new ClipboardEvent("paste", {
            clipboardData: transfer,
            bubbles: true,
            cancelable: true,
            composed: true,
          }),
        );
      } else if (drop) {
        dispatch(
          target,
          new DragEvent("drop", {
            dataTransfer: transfer,
            bubbles: true,
            cancelable: true,
            composed: true,
          }),
        );
      } else {
        target.files = transfer.files;
        dispatch(target, new Event("input", { bubbles: true, composed: true }));
        dispatch(target, new Event("change", { bubbles: true }));
      }
      for (const { scan } of prepared)
        if (scan.event)
          chrome.runtime
            .sendMessage({ op: "incident", event: scan.event, flag: "masked" })
            .catch(() => {});
      globalThis.glyftixAnimate?.(
        "file",
        prepared.some(({ scan }) => scan.count) ? "mask" : "safe",
      );
      if (multi)
        return show(
          "Передано сайту копий — " +
            prepared.length +
            ". Проверьте вложения в чате.",
        );
      const [{ copy, scan, aliases }] = prepared;
      show(
        "Проверьте вложение " +
          copy.name +
          ". " +
          (scan.count
            ? "Замен — " +
              scan.count +
              (aliases.length ? "." : ". Без восстановления.")
            : "Совпадений нет."),
      );
    } catch (e) {
      globalThis.glyftixAnimate?.(
        "file",
        /отменена/.test(e.message)
          ? ""
          : /политик|совпадения/.test(e.message)
            ? "block"
            : "offline",
      );
      show(
        (multi
          ? "Файл " + position + ". Ничего не прикреплено. "
          : imageFile(files[0])
            ? "Изображение не прикреплено. "
            : "Таблица не прикреплена. ") +
          (/[а-яё]/i.test(e.message)
            ? e.message
            : "Проверьте подключение к Web."),
        true,
      );
    } finally {
      pending = false;
    }
  }
  function intercept(e) {
    if (replay.has(e) || !chrome.runtime?.id) return;
    const drop = e.type === "drop",
      paste = e.type === "paste";
    const target = e.composedPath()[0];
    if (
      !drop &&
      !paste &&
      !(target instanceof HTMLInputElement && target.type === "file")
    )
      return;
    const files = Array.from(
      paste
        ? e.clipboardData?.files || []
        : drop
          ? e.dataTransfer?.files || []
          : target.files,
    );
    if (e.type === "change" && cleared.delete(target) && !files.length)
      return stop(e);
    if (
      !files.some(imageFile) &&
      (paste ||
        location.hostname !== "chatgpt.com" ||
        !files.some((f) => /\.(?:xlsx?|xlsm|xlsb|ods|csv|tsv)$/i.test(f.name)))
    )
      return;
    stop(e);
    if (e.type === "input") cleared.add(target);
    if (!drop && !paste) target.value = "";
    if (e.isTrusted) void replace(files, target, drop, paste);
  }
  for (const type of ["input", "change", "drop", "paste"])
    window.addEventListener(type, intercept, true);
  if (location.hostname !== "chatgpt.com") return;
  // Only watch new workbooks following a trusted click. The label in the
  // response, side viewer and final file name may all differ.
  let watching = false,
    closePreview;
  function preview(session, result, pairs) {
    closePreview?.();
    const host = document.createElement("div");
    host.setAttribute("data-glyftix-sheet", "");
    host.style.cssText =
      "position:fixed;right:10px;top:10px;bottom:10px;width:min(58vw,980px);min-width:min(95vw,460px);z-index:2147483645;border-radius:16px;box-shadow:0 12px 50px #16173355;overflow:hidden;";
    const root = host.attachShadow({ mode: "closed" });
    const frame = document.createElement("iframe");
    frame.style.cssText = "width:100%;height:100%;border:0";
    frame.title = "glyftix";
    const channel = new MessageChannel();
    const close = () => {
      clearInterval(timer);
      channel.port1.close();
      host.remove();
      window.removeEventListener("keydown", escape, true);
      window.removeEventListener("pagehide", close);
      closePreview = null;
    };
    const escape = (e) => {
      if (e.key === "Escape") close();
    };
    const timer = setInterval(() => {
      if (!host.isConnected || vault.state().session !== session) close();
    }, 500);
    window.addEventListener("keydown", escape, true);
    window.addEventListener("pagehide", close);
    closePreview = close;
    let sent = false;
    channel.port1.onmessage = ({ data }) => {
      if (data === "close" || vault.state().session !== session) return close();
      if (data === "ready" && !sent) {
        sent = true;
        channel.port1.postMessage({
          preview: result.preview,
          saved: result.saved,
          pairs,
        });
      }
    };
    frame.onload = () =>
      frame.contentWindow?.postMessage(
        "glyftix-sheet",
        chrome.runtime.getURL("").slice(0, -1),
        [channel.port2],
      );
    frame.src = chrome.runtime.getURL("sheet.html");
    root.append(frame);
    document.documentElement.append(host);
    setTimeout(() => {
      if (!sent && host.isConnected) close();
    }, 3000);
  }
  function downloadClick(el) {
    if (
      !el?.closest ||
      el.closest(
        vault.userSelector +
          ",form,nav,[contenteditable=true],[data-glyftix-sheet]",
      )
    )
      return false;
    const control = el.closest(
      "a,button,[role=button],[download],[data-testid*=download]",
    );
    if (control) {
      const label =
        [
          "aria-label",
          "title",
          "data-testid",
          "download",
          "href",
          "data-tooltip",
        ]
          .map((k) => control.getAttribute(k))
          .join(" ") +
        " " +
        control.textContent;
      if (
        /скачать|загрузить|download|\.xlsx/i.test(label) ||
        control.hasAttribute("download")
      )
        return true;
      for (
        let node = control, i = 0;
        node && i < 5;
        node = node.parentElement, i++
      ) {
        if (node.textContent.length < 450 && /\.xlsx/i.test(node.textContent))
          return true;
      }
    }
    return /\.xlsx\s*$/i.test(el.textContent) && el.textContent.length < 180;
  }
  window.addEventListener(
    "click",
    async (e) => {
      if (
        !e.isTrusted ||
        watching ||
        !chrome.runtime?.id ||
        !downloadClick(e.target)
      )
        return;
      const keys = vault.downloadKeys();
      if (!keys.length) return;
      const { session } = vault.state();
      const anchor = e.target.closest("a[download]");
      const direct =
        anchor?.href.startsWith("blob:" + location.origin + "/") &&
        /\.xlsx$/i.test(anchor.download);
      const start = Date.now();
      if (direct) stop(e);
      watching = true;
      try {
        let file;
        if (direct) {
          const blob = await (await fetch(anchor.href)).blob();
          if (!blob.size || blob.size > 4194304)
            throw Error("Нужна таблица до 4 МБ.");
          const encoded = await encodeFile(blob);
          const { text } = await send({
            op: "read-table",
            kind: "xlsx",
            encoded,
          });
          const found = [
            ...new Set(text.match(/\[[A-Z_]+_\d{1,3}_[a-z]{12}\]/g) || []),
          ];
          file = {
            op: "save-blob",
            encoded,
            name: anchor.download,
            keys: found,
          };
        } else {
          file = {
            op: "save-reply",
            ...(await send({ op: "wait-reply", keys, start })),
          };
        }
        if (!vault.confirmDownload(session, file.keys))
          throw Error("Метки не совпадают с текущим диалогом.");
        const pairs = {};
        for (const key of file.keys) {
          const value = vault.restore(session, key).restored;
          if (!value) throw Error("Проверьте метки текущего диалога.");
          pairs[key] = value;
        }
        const result = await send({ ...file, pairs });
        if (vault.state().session === session) {
          show(
            "Восстановлено значений — " +
              result.count +
              ". Готовый XLSX сохранён в Downloads.",
          );
          preview(session, result, pairs);
        }
      } catch (error) {
        if (vault.state().session === session)
          show(
            "Восстановление не выполнено. " +
              (/[а-яё]/i.test(error.message)
                ? error.message
                : "Проверьте обработчик Web."),
            true,
          );
      } finally {
        watching = false;
      }
    },
    true,
  );
})();
