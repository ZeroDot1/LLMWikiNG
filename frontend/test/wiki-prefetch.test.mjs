import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(new URL("../../static/js/wiki-prefetch.js", import.meta.url), "utf8");
const { eligibleWikiUrl } = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);
const current = "https://example.test/LLMWikiNG/wiki/dev/current";

test("prefetch accepts only another page in the current wiki", () => {
  assert.equal(
    eligibleWikiUrl("/LLMWikiNG/wiki/dev/next", current, "/LLMWikiNG"),
    "https://example.test/LLMWikiNG/wiki/dev/next",
  );
  for (const href of [
    current,
    "/LLMWikiNG/wiki/other/next",
    "/LLMWikiNG/wiki/dev/next?format=html",
    "/LLMWikiNG/wiki/dev/current#section",
    "/LLMWikiNG/wiki/dev/next/export",
    "https://outside.test/LLMWikiNG/wiki/dev/next",
  ]) {
    assert.equal(eligibleWikiUrl(href, current, "/LLMWikiNG"), null);
  }
});
