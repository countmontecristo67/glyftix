// Feed synthetic cases only. Each line starts an isolated tab session.
const { createInterface } = require("node:readline");
const { webcrypto } = require("node:crypto");
global.crypto = webcrypto;
global.window = { addEventListener() {} };
global.location = new URL("https://chatgpt.com/c/benchmark");
require("../extension/vault.js");
const vault = global.glyftixVault;
createInterface({ input: process.stdin }).on("line", (line) => {
  const [text, result] = JSON.parse(line);
  vault.clear();
  const id = vault.state().session;
  const masked = vault.mask(id, text, result);
  const aliases = vault.scanOptions().aliases;
  const exact = !!masked && vault.restore(id, masked).restored === text;
  const repeat = !!masked && vault.mask(id, text, result) === masked;
  vault.clear();
  const isolated =
    !!masked &&
    vault.state().count === 0 &&
    !vault.restore(vault.state().session, masked).restored;
  console.log(JSON.stringify({ masked, aliases, exact, repeat, isolated }));
});
