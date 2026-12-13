import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(new URL("../../static/js/wiki-prefetch.js", import.meta.url), "utf8");
const { eligibleHtmlUrl, eligibleWikiSwap } = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);
const current = "https://example.test/LLMWikiNG/wiki/dev/current";

test("prefetch accepts internal HTML pages across the UI", () => {
  assert.equal(
    eligibleHtmlUrl("/LLMWikiNG/wiki/dev/next", current, "/LLMWikiNG"),
    "https://example.test/LLMWikiNG/wiki/dev/next",
  );
  assert.equal(eligibleHtmlUrl("/LLMWikiNG/settings", current, "/LLMWikiNG"), "https://example.test/LLMWikiNG/settings");
  assert.equal(eligibleHtmlUrl("/LLMWikiNG/search?q=async", current, "/LLMWikiNG"), "https://example.test/LLMWikiNG/search?q=async");
  assert.equal(eligibleHtmlUrl("/LLMWikiNG/export", current, "/LLMWikiNG"), "https://example.test/LLMWikiNG/export");
  assert.equal(eligibleHtmlUrl("/LLMWikiNG/raw", current, "/LLMWikiNG"), "https://example.test/LLMWikiNG/raw");
  assert.equal(eligibleHtmlUrl("/LLMWikiNG/wiki/other/next", current, "/LLMWikiNG"), "https://example.test/LLMWikiNG/wiki/other/next");
  for (const href of [
    current,
    "/LLMWikiNG/wiki/dev/current#section",
    "/LLMWikiNG/wiki/dev/next/export",
    "/LLMWikiNG/pending/ingest/file.md",
    "/LLMWikiNG/admin/sync",
    "/LLMWikiNG/logout",
    "/LLMWikiNG/api/v1/wikis",
    "/LLMWikiNG/static/js/app.js",
    "/LLMWikiNG/export/example.md?download=1",
    "https://outside.test/LLMWikiNG/wiki/dev/next",
  ]) {
    assert.equal(eligibleHtmlUrl(href, current, "/LLMWikiNG"), null);
  }
  assert.equal(eligibleWikiSwap("/LLMWikiNG/wiki/dev/next", current, "/LLMWikiNG"), true);
  assert.equal(eligibleWikiSwap("/LLMWikiNG/settings", current, "/LLMWikiNG"), false);
  assert.equal(eligibleWikiSwap("/LLMWikiNG/wiki/other/next", current, "/LLMWikiNG"), false);
});
