"""Watcher index preparation stays off the event loop and within the wiki."""

import pytest


@pytest.mark.asyncio
async def test_changed_markdown_is_prepared_and_queued(tmp_project):
    from services.watcher import _index_changed_file

    source = tmp_project / "wikis" / "main" / "changed.md"
    source.write_text("---\ntype: Concept\ntags: [async]\n---\n# Changed\n\nBody\n", encoding="utf-8")

    class Indexer:
        document = None

        async def index_document_async(self, **document):
            self.document = document

    indexer = Indexer()
    await _index_changed_file("main", source, indexer)

    assert indexer.document["doc_id"] == "changed"
    assert indexer.document["title"] == "Changed"
    assert "Body" in indexer.document["content"]
