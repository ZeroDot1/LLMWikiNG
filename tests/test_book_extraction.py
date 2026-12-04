"""Run the actual CLI extraction code on a generated, reordered EPUB book."""

import re
import subprocess
import sys
import os
from pathlib import Path


def test_epub_extraction_respects_spine_and_readable_paragraphs(tmp_path):
    from ebooklib import epub

    book = epub.EpubBook()
    book.set_identifier("mcp-book-regression")
    book.set_title("Synthetic test book")
    book.set_language("en")
    second = epub.EpubHtml(title="Second", file_name="second.xhtml")
    second.content = '<h1>Second chapter</h1><p>Final paragraph.</p>'
    first = epub.EpubHtml(title="First", file_name="first.xhtml")
    first.content = ('<h1>First chapter</h1><p>Text with tabs and letters.</p>'
                     '<script>SECRET_SCRIPT_BODY</script><style>SECRET_STYLE_BODY</style>'
                     '<p>Another paragraph<br/>A new line.</p>')
    # ZIP manifest order differs from the intended reading order.
    book.add_item(second)
    book.add_item(first)
    book.spine = [first, second]
    book.toc = [first, second]
    book.add_item(epub.EpubNcx())
    source = tmp_path / "sample.epub"
    epub.write_epub(str(source), book)

    script = (Path(__file__).resolve().parents[1] / "wiki.sh").read_text()
    extraction = re.search(r'SOURCE_TEXT=\$\(python3 - "\$SOURCE_FILE" <<\'PY\'\n(.*?)\nPY', script, re.S)
    assert extraction is not None
    result = subprocess.run([sys.executable, "-", str(source)], input=extraction.group(1),
                            capture_output=True, text=True, check=True)
    assert result.stdout.index("First chapter") < result.stdout.index("Second chapter")
    assert "SECRET_SCRIPT_BODY" not in result.stdout
    assert "SECRET_STYLE_BODY" not in result.stdout
    assert "Text with tabs and letters." in result.stdout
    assert "\\n" not in result.stdout
    assert "\n\n" in result.stdout


def test_ingest_cleaning_treats_quoted_titles_as_data(tmp_path):
    script_path = Path(__file__).resolve().parents[1] / "wiki.sh"
    script = script_path.read_text()
    cleaning = re.search(r'    CLEANED_TEXT=\$\(python3.*?2>/dev/null\)', script, re.S)
    assert cleaning is not None
    title = "Book '''; raise RuntimeError('title interpreted as code'); #"
    env = dict(os.environ, PROJECT_ROOT=str(script_path.parent), PAGE_TITLE=title,
               SOURCE_TEXT="# Book\n\nA readable paragraph.")
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env["PATH"]
    result = subprocess.run(["bash", "-euc", cleaning.group(0) + '\nprintf "%s" "$CLEANED_TEXT"'],
                            env=env, capture_output=True, text=True, check=True)
    assert "A readable paragraph." in result.stdout
