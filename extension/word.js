// The parent page never receives the value or a port with access to it.
window.addEventListener("message", function init(e) {
  if (
    e.source !== parent ||
    !chrome.runtime
      .getManifest()
      .content_scripts[0].matches.some(
        (pattern) => new URL(pattern).origin === e.origin,
      ) ||
    !e.ports[0] ||
    e.data !== "glyftix-word"
  )
    return;
  window.removeEventListener("message", init);
  const channel = e.ports[0];
  channel.onmessage = ({ data }) => {
    const word = document.body;
    word.style.color = data.color;
    if (data.value === undefined) return;
    word.style.fontSize = data.size;
    word.style.fontWeight = data.weight;
    word.style.lineHeight = data.line;
    word.style.fontStyle = data.style;
    word.textContent = data.value;
    const width = Math.ceil(word.getBoundingClientRect().width);
    word.style.maxWidth = "100%";
    const measure = () =>
      channel.postMessage({ width, height: word.scrollHeight });
    new ResizeObserver(measure).observe(word);
    measure();
  };
  channel.postMessage("ready");
});
