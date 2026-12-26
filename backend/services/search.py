# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Volltextsuche (Matrix-Index FTS5 + lokaler Fallback).

Portiert aus llmWiki.py.
"""

import asyncio
from collections import OrderedDict
import concurrent.futures
import os
import threading

from services.async_utils import run_blocking
import re

from core.config import (
    RAW_DIR,
    EXPORT_DIR,
    BASE_PATH,
    PROJECT_ROOT,
    wiki_path,
)
from services.wiki import get_all_wiki_pages, is_text_file

TAG_SYNTAX_RE = re.compile(r'(?:^|\s)(?:tag:([\w-]+)|#([\w-]+))')
_PAGE_CACHE_MAX_BYTES = 16 * 1024 * 1024
_PAGE_CACHE: OrderedDict[str, tuple[int, int, int, str, str, str, list[str]]] = OrderedDict()
_PAGE_CACHE_BYTES = 0
_PAGE_CACHE_LOCK = threading.Lock()
_SEARCH_SYNC_POOL = concurrent.futures.ThreadPoolExecutor(
    max_workers=min(8, max(4, (os.cpu_count() or 4) // 2)),
    thread_name_prefix="search-sync",
)


def _search_document(path) -> tuple[str, str, str, list[str]]:
    """Return parsed page data from a small, invalidation-safe LRU cache."""
    global _PAGE_CACHE_BYTES
    from services.tags import extract_tags

    stat = path.stat()
    key = str(path)
    with _PAGE_CACHE_LOCK:
        cached = _PAGE_CACHE.get(key)
        if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
            _PAGE_CACHE.move_to_end(key)
            return cached[3], cached[4], cached[5], cached[6]

    content = path.read_text(encoding="utf-8", errors="replace")
    clean = re.sub(r"^---.*?---\s*", "", content, flags=re.DOTALL)
    title_match = re.search(r"^#\s+(.+)$", clean, re.MULTILINE)
    title = title_match.group(1) if title_match else path.stem.replace("-", " ").title()
    tags = extract_tags(content)
    # Account conservatively for Python string/list overhead without retaining
    # the original body. Very large pages are parsed normally but never cached.
    weight = len(content.encode("utf-8", errors="replace")) * 3 + 1024
    if weight <= _PAGE_CACHE_MAX_BYTES:
        item = (stat.st_mtime_ns, stat.st_size, weight, clean, clean.lower(), title, tags)
        with _PAGE_CACHE_LOCK:
            previous = _PAGE_CACHE.pop(key, None)
            if previous:
                _PAGE_CACHE_BYTES -= previous[2]
            while _PAGE_CACHE and _PAGE_CACHE_BYTES + weight > _PAGE_CACHE_MAX_BYTES:
                _, evicted = _PAGE_CACHE.popitem(last=False)
                _PAGE_CACHE_BYTES -= evicted[2]
            _PAGE_CACHE[key] = item
            _PAGE_CACHE_BYTES += weight
    return clean, clean.lower(), title, tags


def parse_search_tags(query: str) -> tuple[str, list[str]]:
    """Extrahiert Tag-Filter aus der Suchanfrage.

    Unterstützt ``tag:tagname`` und ``#tagname`` Syntax.

    Returns:
        Tuple (bereinigter Suchtext, Liste der extrahierten Tags).
    """
    tags = TAG_SYNTAX_RE.findall(query)
    extracted = [t[0] or t[1] for t in tags]
    cleaned = TAG_SYNTAX_RE.sub("", query).strip()
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned, extracted


def local_search(query: str, wiki: str = "main", num_results: int = 10) -> dict:

    """Fallback Volltextsuche. Unterstützt 'all' für Cross-Wiki-Suche und Tag-Suche."""
    from services.tags import normalize_tag

    results: list[dict] = []
    cleaned_query, search_tags = parse_search_tags(query)
    query_lower = cleaned_query.lower()
    norm_search_tags = [normalize_tag(t) for t in search_tags if t]
    normalized_query_tag = normalize_tag(query_lower) if query_lower else ""
    normalized_tag_cache: dict[tuple[str, ...], frozenset[str]] = {}

    def normalized_page_tags(page_tags: list[str]) -> frozenset[str]:
        """Normalize repeated tag sets once per search, not once per page."""
        key = tuple(page_tags)
        normalized = normalized_tag_cache.get(key)
        if normalized is None:
            normalized = frozenset(normalize_tag(tag) for tag in key)
            normalized_tag_cache[key] = normalized
        return normalized

    def snippet_of(content: str, q: str) -> str:
        if not q:
            clean = re.sub(r"^---.*?---\s*", "", content, flags=re.DOTALL)
            return clean[:150].replace("\n", " ").strip() + "..."
        idx = content.lower().find(q)
        if idx == -1:
            clean = re.sub(r"^---.*?---\s*", "", content, flags=re.DOTALL)
            return clean[:150].replace("\n", " ").strip() + "..."
        start = max(0, idx - 80)
        end = min(len(content), idx + 120)
        snip = content[start:end].replace("\n", " ").strip()
        if start > 0:
            snip = "..." + snip
        if end < len(content):
            snip = snip + "..."
        return snip

    wikis_to_search = []
    if wiki == "all":
        from core.config import list_wikis

        wikis_to_search = [w.get("slug") or w.get("name") for w in list_wikis()]
    else:
        wikis_to_search = [item.strip() for item in wiki.split(",") if item.strip()]

    for w in wikis_to_search:
        root = wiki_path(w, create=False)
        if root.exists():
            for page in get_all_wiki_pages(w):
                # Resolve against the wiki root used for this search. The
                # page catalogue may belong to a configured or isolated
                # project root different from this module's import-time root.
                f = root / page.get("bundle_path", f"{page['slug']}.md")
                if not f.is_file():
                    continue
                try:
                    clean_content, clean_content_lower, title, page_tags = _search_document(f)
                    score = 0

                    if norm_search_tags:
                        norm_page_tags = normalized_page_tags(page_tags)
                        if not all(tag in norm_page_tags for tag in norm_search_tags):
                            continue
                        if not query_lower:
                            score = 20

                    if query_lower:
                        if query_lower in title.lower():
                            score += 10
                        occurrence_count = clean_content_lower.count(query_lower)
                        score += occurrence_count

                        # YAML parsing and hashtag extraction are materially more
                        # expensive than text matching. Only inspect tags when an
                        # exact query/tag match can affect this result or when a
                        # candidate is returned (for its response metadata).
                        page_tag_set = normalized_page_tags(page_tags)
                        if query_lower in page_tag_set or normalized_query_tag in page_tag_set:
                            score += 15

                    if score > 0:
                        results.append(
                            {
                                "title": title,
                                "slug": page["slug"],
                                "path": f"wiki/{f.relative_to(root).as_posix()}",
                                "wiki": w,
                                "url": f"{BASE_PATH}/wiki/{w}/{page['slug']}",
                                "snippet": snippet_of(clean_content, query_lower),
                                "score": score,
                                "tags": page_tags,
                            }
                        )
                except Exception:
                    pass

    if RAW_DIR.exists() and not norm_search_tags:
        for f in sorted(RAW_DIR.iterdir()):
            if f.is_file() and f.name != ".gitkeep" and is_text_file(f.name):
                try:
                    content = f.read_text(encoding="utf-8", errors="replace")
                    score = 0
                    if query_lower and query_lower in f.name.lower():
                        score += 8
                    if query_lower and query_lower in content.lower():
                        score += content.lower().count(query_lower)
                    if score > 0:
                        results.append(
                            {
                                "title": f"Rohquelle: {f.name}",
                                "slug": f.stem,
                                "path": f"raw/{f.name}",
                                "wiki": "global",
                                "url": f"/raw/{f.name}",
                                "snippet": snippet_of(content, query_lower),
                                "score": score,
                            }
                        )
                except Exception:
                    pass

    if EXPORT_DIR.exists() and not norm_search_tags:
        for f in sorted(EXPORT_DIR.iterdir()):
            if f.is_file() and f.name != ".gitkeep" and is_text_file(f.name):
                if wiki != "all" and not f.name.startswith(f"{wiki}__"):
                    continue
                try:
                    content = f.read_text(encoding="utf-8", errors="replace")
                    score = 0
                    if query_lower and query_lower in f.name.lower():
                        score += 8
                    if query_lower and query_lower in content.lower():
                        score += content.lower().count(query_lower)
                    if score > 0:
                        export_wiki = "global"
                        if "__" in f.name:
                            export_wiki = f.name.split("__")[0]
                        results.append(
                            {
                                "title": f"Exportiert: {f.name}",
                                "slug": f.stem,
                                "path": f"output_docs/{f.name}",
                                "wiki": export_wiki,
                                "url": f"/export/{f.name}",
                                "snippet": snippet_of(content, query_lower),
                                "score": score,
                            }
                        )
                except Exception:
                    pass

    results.sort(key=lambda x: x["score"], reverse=True)
    return {"results": results[:max(0, num_results)], "error": None}


async def matrix_search(query: str, wiki: str = "main", num_results: int = 60) -> dict:
    """Projekt-Matrix-Suche: persistente SQLite-Shards (Hauptsuchsystem).

    Nutzt den ``MatrixSearcher``. Der dateibasierte Fallback bleibt für
    Installationen ohne Matrix-Shards verfügbar; bei defekten Shards wird
    stattdessen ein klarer Fehler geliefert, damit kein paralleler Vollscan
    die Anwendung zusätzlich belastet.
    """
    try:
        from services.matrix_searcher import MatrixSearcher
    except ImportError:
        return await run_blocking(local_search, query, wiki, num_results)

    cleaned_query, search_tags = parse_search_tags(query)
    effective_query = cleaned_query or query
    if len(effective_query.strip()) < 2:
        return {"results": [], "error": None}

    try:
        searcher = MatrixSearcher()
        wiki_ids = ["all"] if wiki == "all" else [item.strip() for item in wiki.split(",") if item.strip()]
        data = await searcher.search(
            wiki_ids=wiki_ids, query=effective_query, limit=num_results, tags=search_tags
        )
    except Exception as exc:
        log = __import__("logging").getLogger("llmwiking.matrix")
        log.warning("matrix_search fällt auf lokale Suche zurück: %s", exc)
        return {"results": [], "error": f"Matrix search failed: {exc}", "source": "matrix"}

    results = []
    for item in data.get("results", []):
        md_path = item.get("path", "").replace("wikis/" + item.get("wiki", "") + "/", "")
        results.append(
            {
                "title": item.get("title", ""),
                "slug": item.get("slug", md_path.rstrip(".md")),
                "path": f"wikis/{item.get('wiki', wiki)}/{md_path}",
                "wiki": item.get("wiki", wiki),
                "url": item.get("url", ""),
                "snippet": item.get("snippet", ""),
                "score": abs(item.get("score", 0)),
                "tags": item.get("tags", []),
                "doc_type": item.get("doc_type", "concept"),
                "timestamp": item.get("timestamp") or item.get("updated_at", ""),
                "source": "matrix",
            }
        )
        results[-1]["search_time_ms"] = data.get("search_time_ms", 0)
        results[-1]["shards_queried"] = data.get("shards_queried", 0)

    # An empty result from a successfully queried Matrix index is authoritative.
    # Falling back to a recursive Markdown scan on every miss caused severe
    # latency and disk contention under concurrent agent traffic.
    attempted_shards = max(0, data.get("shards_available", 0) - data.get("shards_pruned", 0))
    if attempted_shards and data.get("shards_failed", 0) == attempted_shards:
        return {
            "results": [],
            "error": "All Matrix shards failed to answer the search.",
            "source": "matrix",
            "shards_queried": 0,
            "shards_available": data["shards_available"],
        }

    if not results and data.get("shards_available", 0) == 0:
        return await run_blocking(local_search, query, wiki, num_results)

    return {
        "results": results,
        "error": None,
        "search_time_ms": data.get("search_time_ms", 0),
        "shards_queried": data.get("shards_queried", 0),
        "source": "matrix",
    }



def search_wiki(query: str, wiki: str = "main", num_results: int = 10) -> dict:
    """Pure-Matrix-Suche (synchron): Matrix vor lokalem Fallback.

    Laeuft ohne externe Binary und ist der einzige Suchpfad.
    Nutzt einen separaten Thread, um asyncio.run() sicher aus einem
    bereits laufenden Event-Loop (FastAPI) heraus aufzurufen.
    """
    try:
        from services.matrix_searcher import MatrixSearcher
        import concurrent.futures

        def _run_search() -> dict:
            return asyncio.run(
                MatrixSearcher().search(
                    wiki_ids=["all"] if wiki == "all" else [wiki],
                    query=query,
                    limit=num_results,
                )
            )

        # asyncio.run() scheitert in einem laufenden Loop; daher in
        # einem separaten Thread ausfuehren, der einen eigenen Loop hat.
        try:
            asyncio.get_running_loop()
            # Wir sind in einem laufenden Loop → wiederverwendbaren Pool nutzen
            data = _SEARCH_SYNC_POOL.submit(_run_search).result(timeout=15)
        except RuntimeError:
            # Kein laufender Loop → asyncio.run() ist sicher
            data = _run_search()

        if data.get("results"):
            results = []
            for item in data["results"]:
                md_path = item.get("path", "").replace(
                    "wikis/" + item.get("wiki", "") + "/", ""
                )
                results.append(
                    {
                        "title": item.get("title", ""),
                        "slug": item.get("slug", ""),
                        "path": f"wikis/{item.get('wiki', wiki)}/{md_path}",
                        "wiki": item.get("wiki", wiki),
                        "url": item.get("url", ""),
                        "snippet": item.get("snippet", ""),
                        "score": abs(item.get("score", 0)),
                        "tags": item.get("tags", []),
                        "source": "matrix",
                    }
                )
            return {"results": results, "error": None}
    except ImportError, Exception:
        pass
    return local_search(query, wiki)
