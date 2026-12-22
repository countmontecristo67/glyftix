window.addEventListener("message", function init(e) {
  if (
    e.source !== parent ||
    e.origin !== "https://chatgpt.com" ||
    e.data !== "glyftix-sheet" ||
    !e.ports[0]
  )
    return;
  window.removeEventListener("message", init);
  const port = e.ports[0];
  document.querySelector("button").onclick = () => port.postMessage("close");
  port.onmessage = ({ data }) => {
    document.querySelector("p").textContent =
      "Файл сохранён в Downloads · " + data.saved;
    const table = document.querySelector("table");
    for (const row of data.preview.split("\n")) {
      const tr = table.insertRow();
      for (const text of row.split("\t")) {
        const td = tr.insertCell();
        td.textContent = text.replace(/\[[A-Z_]+_\d{1,3}_[a-z]{12}\]/g, (k) => {
          if (!Object.hasOwn(data.pairs, k)) return k;
          td.className = "mark";
          return data.pairs[k];
        });
      }
    }
  };
  port.postMessage("ready");
});
