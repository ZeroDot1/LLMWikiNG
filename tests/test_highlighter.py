"""Focused checks for browser fallback syntax highlighting."""

import shutil
import subprocess
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required")
def test_common_language_lexers_and_html_escaping():
    script = r"""
globalThis.window = {};
globalThis.document = { readyState: "loading", addEventListener() {} };
const { highlightCode } = await import("./static/js/highlighter.js");
const samples = [
  ["html", "<main class=\"app\">Hello</main>", "hl-tag"],
  ["c", "int main() { return 0; }", "hl-keyword"],
  ["cpp", "template <typename T> class Box {}", "hl-keyword"],
  ["c#", "public class Widget { public string Name; }", "hl-keyword"],
  ["rust", "pub fn main() { let value = true; }", "hl-keyword"],
  ["css", ".card { color: red; }", "hl-property"],
  ["php", "<?php echo 'hello'; ?>", "hl-keyword"],
  ["java", "public class App { static void main() {} }", "hl-keyword"],
  ["go", "package main\nfunc main() {}", "hl-keyword"],
  ["kotlin", "fun main() { val ready = true }", "hl-keyword"],
  ["ruby", "class Widget\n  def run; end\nend", "hl-keyword"],
  ["swift", "struct Item { let name: String }", "hl-keyword"]
];
for (const [language, code, expectedClass] of samples) {
  const result = highlightCode(code, language);
  if (!result.includes(expectedClass)) throw new Error(`No ${expectedClass} for ${language}: ${result}`);
}
const hostile = highlightCode("<script>alert(1)</script>", "html");
if (hostile.includes("<script>")) throw new Error("HTML input was not escaped");
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
