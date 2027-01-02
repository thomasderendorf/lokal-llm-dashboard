const assert = require("node:assert/strict");

global.window = global;
const { modelKey, matchesModelLog } = require(
  "../src/dashboard/web/model-identity.js",
);

const first = {
  id: "target-a",
  hostname: "node-a",
  aliases: ["node-a.local"],
};
const second = {
  id: "target-b",
  hostname: "node-b",
};
assert.notEqual(modelKey(first, "same-model"), modelKey(second, "same-model"));

const firstLog = {
  app_name: "llama-server-same-model",
  hostname: "node-a.local",
};
const secondLog = {
  app_name: "llama-server-same-model",
  hostname: "node-b",
};
assert.equal(matchesModelLog(first, "same-model", firstLog), true);
assert.equal(matchesModelLog(first, "same-model", secondLog), false);
assert.equal(matchesModelLog(second, "same-model", secondLog), true);
