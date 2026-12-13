import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const listeners = new Map();
const one = "https://example.test/LLMWikiNG/wiki/dev/one";
const two = "https://example.test/LLMWikiNG/wiki/dev/two";
let currentMain;
let fetchCount = 0;
let reloadCount = 0;
let pushCount = 0;
let scrollY = 123;

function main() {
  return {
    querySelector: (selector) => selector === ".wiki-article" ? {} : null,
    replaceWith(next) { currentMain = next; },
    focus() {},
  };
}
currentMain = main();

class TestElement {
  constructor(href) { this.href = href; this.target = ""; }
  closest() { return this; }
  hasAttribute() { return false; }
}
globalThis.Element = TestElement;
globalThis.Node = class {};
globalThis.location = {
  href: one,
  assign(url) { this.href = url; },
  reload() { reloadCount += 1; },
};
globalThis.history = {
  pushState(_state, _unused, url) { pushCount += 1; location.href = url; },
  scrollRestoration: "auto",
};
globalThis.window = {
  BASE_PATH: "/LLMWikiNG",
  get scrollY() { return scrollY; },
  scrollTo(_x, y) { scrollY = y; },
  addEventListener(name, callback) { listeners.set(name, callback); },
};
globalThis.document = {
  title: "One",
  body: { classList: { remove() {} } },
  querySelector(selector) {
    if (selector === "main#main-content") return currentMain;
    if (selector === ".wiki-article" || selector === "main#main-content .wiki-article") return {};
    return null;
  },
  importNode() { return main(); },
  addEventListener(name, callback) { listeners.set(name, callback); },
};
globalThis.DOMParser = class {
  parseFromString(html) {
    return { title: html, querySelector: (selector) => selector === "main#main-content" ? main() : null };
  }
};
globalThis.fetch = async (url) => {
  fetchCount += 1;
  return {
    ok: true,
    url,
    headers: { get: () => "text/html; charset=utf-8" },
    text: async () => url === one ? "One" : "Two",
  };
};

const source = await readFile(new URL("../../static/js/wiki-prefetch.js", import.meta.url), "utf8");
await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);

test("wiki click swaps main content without hover and Back restores it", async () => {
  let prevented = false;
  listeners.get("click")({
    defaultPrevented: false,
    button: 0,
    target: new TestElement(two),
    preventDefault() { prevented = true; },
  });
  await new Promise(setImmediate);
  assert.equal(prevented, true);
  assert.equal(fetchCount, 1);
  assert.equal(pushCount, 1);
  assert.equal(document.title, "Two");
  assert.equal(location.href, two);
  assert.equal(scrollY, 0);

  location.href = one;
  listeners.get("popstate")();
  await new Promise(setImmediate);
  assert.equal(fetchCount, 2);
  assert.equal(pushCount, 1);
  assert.equal(document.title, "One");
  assert.equal(scrollY, 123);
  assert.equal(reloadCount, 0);
});
