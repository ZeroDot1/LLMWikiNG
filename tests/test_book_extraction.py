"""Run the actual CLI extraction code on a generated, reordered EPUB book."""

import re
import subprocess
import sys
import os
from pathlib import Path
import pytest


def _write_text_pdf(path):
    content = b"BT /F1 12 Tf 72 720 Td (Complete synthetic document text.) Tj ET"
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream"]
    data = b"%PDF-1.4\n"
    offsets = []
    for number, item in enumerate(objects, 1):
        offsets.append(len(data))
        data += str(number).encode() + b" 0 obj\n" + item + b"\nendobj\n"
    xref = len(data)
    data += b"xref\n0 6\n0000000000 65535 f \n"
    data += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    data += f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(data)


@pytest.mark.parametrize("missing_poppler", [False, True])
def test_pdf_extraction_with_and_without_system_converter(tmp_path, missing_poppler):
    source = tmp_path / "synthetic.pdf"
    _write_text_pdf(source)
    script = (Path(__file__).resolve().parents[1] / "wiki.sh").read_text()
    extraction = re.search(r'SOURCE_TEXT=\$\("\$PYTHON" - "\$SOURCE_FILE" <<\'PY\'\n(.*?)\nPY', script, re.S)
    prefix = ""
    if missing_poppler:
        prefix = ("import subprocess\n"
                  "def unavailable(*args, **kwargs): raise FileNotFoundError('pdftotext')\n"
                  "subprocess.run = unavailable\n")
    result = subprocess.run([sys.executable, "-", str(source)], input=prefix + extraction.group(1),
                            capture_output=True, text=True, check=True, cwd=Path(__file__).resolve().parents[1])
    assert "Complete synthetic document text." in result.stdout


def test_epub_extraction_respects_spine_and_readable_paragraphs(tmp_path):
    from zipfile import ZipFile

    source = tmp_path / "sample.epub"
    package = '''<?xml version="1.0"?>
    <package xmlns="http://www.idpf.org/2007/opf" version="3.0">
      <manifest>
        <item id="second" href="second.xhtml" media-type="application/xhtml+xml" />
        <item id="first" href="first.xhtml" media-type="application/xhtml+xml" />
      </manifest>
      <spine><itemref idref="first"/><itemref idref="second"/></spine>
    </package>'''
    with ZipFile(source, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=0)
        archive.writestr("META-INF/container.xml", '''<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
          <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
        </container>''')
        archive.writestr("OEBPS/content.opf", package)
        # ZIP member order differs from the intended reading order.
        archive.writestr("OEBPS/second.xhtml", '<h1>Second chapter</h1><p>Final paragraph.</p>')
        archive.writestr("OEBPS/first.xhtml", (
            '<h1>First chapter</h1><p>Text with tabs and letters.</p>'
            '<script>SECRET_SCRIPT_BODY</script><style>SECRET_STYLE_BODY</style>'
            '<p>Another paragraph<br/>A new line.</p>'
        ))

    from services.epub import extract_epub_text
    result_text = extract_epub_text(str(source))
    assert result_text.index("First chapter") < result_text.index("Second chapter")
    assert "SECRET_SCRIPT_BODY" not in result_text
    assert "SECRET_STYLE_BODY" not in result_text
    assert "Text with tabs and letters." in result_text
    assert "\\n" not in result_text
    assert "\n\n" in result_text

    script = (Path(__file__).resolve().parents[1] / "wiki.sh").read_text()
    extraction = re.search(r'SOURCE_TEXT=\$\("\$PYTHON" - "\$SOURCE_FILE" <<\'PY\'\n(.*?)\nPY', script, re.S)
    assert extraction is not None
    result = subprocess.run(
        [sys.executable, "-", str(source)], input=extraction.group(1),
        capture_output=True, text=True, check=True,
        cwd=Path(__file__).resolve().parents[1],
        env=dict(os.environ, PROJECT_ROOT=str(Path(__file__).resolve().parents[1])),
    )
    assert result.stdout.index("First chapter") < result.stdout.index("Second chapter")
    assert "SECRET_SCRIPT_BODY" not in result.stdout


def test_ingest_cleaning_treats_quoted_titles_as_data(tmp_path):
    script_path = Path(__file__).resolve().parents[1] / "wiki.sh"
    script = script_path.read_text()
    cleaning = re.search(r'    CLEANED_TEXT=\$\("\$PYTHON".*?2>/dev/null\)', script, re.S)
    assert cleaning is not None
    title = "Book '''; raise RuntimeError('title interpreted as code'); #"
    env = dict(os.environ, PROJECT_ROOT=str(script_path.parent), PAGE_TITLE=title,
               SOURCE_TEXT="# Book\n\nA readable paragraph.", LLMWIKI_PYTHON=sys.executable)
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env["PATH"]
    result = subprocess.run(["bash", "-euc", 'PYTHON="$LLMWIKI_PYTHON"\n' + cleaning.group(0) + '\nprintf "%s" "$CLEANED_TEXT"'],
                            env=env, capture_output=True, text=True, check=True)
    assert "A readable paragraph." in result.stdout
