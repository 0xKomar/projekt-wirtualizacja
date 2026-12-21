// The browser loads public/*.js as plain scripts that share one global scope,
// so a function or variable name used in two files would replace the other one.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

test("top-level names are unique across the browser scripts", () => {
  const dir = path.join(__dirname, "../public");
  const seen = {};
  for (const file of fs.readdirSync(dir).filter((name) => name.endsWith(".js"))) {
    const source = fs.readFileSync(path.join(dir, file), "utf8");
    for (const match of source.matchAll(/^(?:async function|function|const|let|var) ([A-Za-z0-9_$]+)/gm)) {
      const name = match[1];
      assert.ok(!seen[name], `${name} is defined in ${seen[name]} and ${file}`);
      seen[name] = file;
    }
  }
});
