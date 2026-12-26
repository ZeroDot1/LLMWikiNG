# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Projekt Matrix REST-API.

Endpunkte für die persistente Volltextsuche: Suchen, Ingestion, Rebuild,
Health-Check, Prune und Bulk-Ingest. Alle Schreibzugriffe laufen über den
sequentiellen Queue-Worker des ``MatrixIndexer``.
"""

import asyncio

from services.async_utils import run_blocking, run_bounded_parallel
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from core.config import WIKIS_ROOT, load_app_config
from core.paths import is_safe_bundle_file

from services.matrix_indexer import MatrixIndexer
from services.matrix_searcher import MatrixSearcher

from api.deps import get_api_user, require_api_admin

log = logging.getLogger("llmwiking.matrix.api")

router = APIRouter(prefix="/matrix", tags=["matrix"])

SYSTEM_STEMS = {"index", "log", "ingestlater"}


def _matrix_health(*, enabled: bool, registry_exists: bool, indexed: int, queued: int, errors: int) -> tuple[bool, str]:
    """Return service health and completeness separately from an empty index."""
    if not enabled or not registry_exists or errors:
        return False, "unavailable"
    if queued:
        return True, "building"
    return True, "ready"


class IngestPayload(BaseModel):
    wiki_id: str = "main"
    doc_id: str
    title: str = ""
    content: str = ""
    tags: str = ""
    md_path: str = ""
    doc_type: str = "concept"
    sources: list[dict] | None = None


def _content_with_sources(payload: IngestPayload) -> str:
    from services.sources import ensure_source_attribution, read_source_metadata

    try:
        content = ensure_source_attribution(payload.content, payload.sources)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _metadata, normalized = read_source_metadata(content)
    if not normalized:
        raise HTTPException(
            status_code=400,
            detail="At least one source is required for Matrix ingestion; include sources[] or OKF sources metadata.",
        )
    return content


class SearchQuery(BaseModel):
    query: str
    wikis: list[str] = Field(default_factory=lambda: ["main"])
    limit: int = 30
    tags: list[str] = Field(default_factory=list)


def _get_indexer(request: Request) -> MatrixIndexer:
    indexer = getattr(request.app.state, "matrix_indexer", None)
    if indexer is None or not getattr(indexer, "_running", False):
        raise HTTPException(status_code=503, detail="Matrix-Index nicht aktiv")
    return indexer


async def _audit(action: str, details: str, actor: dict | None, request: Request) -> None:
    """Zeichnet Matrix-Operationen im Audit-Log auf (fehlerresistent)."""
    try:
        from services.audit import log_action

        await run_blocking(
            log_action,
            action=action,
            details=details,
            username=(actor or {}).get("username"),
            user_id=(actor or {}).get("id"),
            request=request,
        )
    except Exception:
        pass


async def _index_markdown_file(indexer: MatrixIndexer, wiki_id: str, md_file: Path) -> None:
    document = await run_blocking(_prepare_index_document, wiki_id, md_file)
    if document is not None:
        await indexer.index_document_async(**document)


def _prepare_index_document(wiki_id: str, md_file: Path) -> dict | None:
    """Read and parse one source away from the event loop."""
    from services.tags import extract_tags, normalize_tag

    if not is_safe_bundle_file(md_file, WIKIS_ROOT / wiki_id):
        return None
    try:
        content = md_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    import re

    body = re.sub(r"^---.*?---\s*", "", content, flags=re.DOTALL)
    title_match = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
    title = title_match.group(1).strip() if title_match else md_file.stem.title()
    frontmatter_match = re.search(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
    if not frontmatter_match:
        return None
    from services.okf import _frontmatter

    has_frontmatter, metadata, parse_error = _frontmatter(content)
    if not has_frontmatter or parse_error or metadata is None:
        return None
    concept_type = metadata.get("type")
    if not isinstance(concept_type, str) or not concept_type.strip():
        return None
    doc_type = concept_type.strip().lower()
    tag_list = [normalize_tag(t) for t in extract_tags(content)]
    md_path = str(md_file.relative_to(WIKIS_ROOT / wiki_id)).replace("\\", "/")
    doc_id = md_path[:-3] if md_path.endswith(".md") else md_path
    return {"wiki_id": wiki_id, "doc_id": doc_id, "title": title,
            "content": content, "tags": ",".join(tag_list),
            "md_path": md_path, "doc_type": doc_type}


async def _rebuild_index_async(wiki_id: str, app_state) -> None:
    """Baut den Matrix-Index aus allen Markdown-Dateien neu auf."""
    try:
        indexer: MatrixIndexer | None = getattr(app_state, "matrix_indexer", None)
        if indexer is None:
            return
        rebuild = {
            "state": "running",
            "wiki_id": wiki_id,
            "total": 0,
            "done": 0,
            "current": "",
        }
        app_state.matrix_rebuild = rebuild

        wikis = [wiki_id] if wiki_id != "all" else await run_blocking(_wiki_slugs)
        def collect_files() -> list[tuple[str, Path]]:
            files: list[tuple[str, Path]] = []
            for slug in wikis:
                root = WIKIS_ROOT / slug
                if not root.exists():
                    continue
                for file_path in sorted(root.rglob("*.md")):
                    if not is_safe_bundle_file(file_path, root):
                        continue
                    rel = file_path.relative_to(root)
                    if any(part.startswith(".") for part in rel.parts):
                        continue
                    if file_path.stem not in SYSTEM_STEMS:
                        files.append((slug, file_path))
            return files

        files = await run_blocking(collect_files)
        rebuild["total"] = len(files)
        rebuild["wiki_id"] = wiki_id

        import anyio
        import os

        limiter = anyio.CapacityLimiter(min(24, max(4, os.cpu_count() or 4)))

        async def _index_one(slug: str, f: Path) -> None:
            async with limiter:
                try:
                    await _index_markdown_file(indexer, slug, f)
                except Exception as exc:
                    log.warning("Rebuild: Index-Fehler für %s: %s", f, exc)
                finally:
                    rebuild["done"] += 1
                    rebuild["current"] = str(f)

        async with anyio.create_task_group() as tg:
            for slug, f in files:
                tg.start_soon(_index_one, slug, f)
        await indexer._write_queue.join()
        rebuild["state"] = "done"
    except Exception as exc:
        log.exception("Rebuild fehlgeschlagen")
        app_state.matrix_rebuild = {
            "state": "error",
            "wiki_id": wiki_id,
            "total": 0,
            "done": 0,
            "current": str(exc),
        }


def _wiki_slugs() -> list[str]:
    from core.config import list_wikis

    return [w.get("slug") or w.get("name") for w in list_wikis()]


@router.get("/search")
async def matrix_search_get(
    request: Request,
    q: str = "",
    wikis: str = "main",
    limit: int | None = None,
    user: dict = Depends(get_api_user),
) -> dict:
    if len(q.strip()) < 2:
        raise HTTPException(status_code=400, detail="Suchbegriff zu kurz (min. 2 Zeichen)")
    from core.config import load_app_config
    from services.search import parse_search_tags

    if limit is None:
        cfg = await run_blocking(load_app_config)
        limit = max(1, int(cfg.get("matrix_search_limit", 60)))
    cleaned, tags = parse_search_tags(q)
    searcher = MatrixSearcher()
    wiki_ids = ["all"] if wikis == "all" else [w.strip() for w in wikis.split(",") if w.strip()]
    data = await searcher.search(wiki_ids=wiki_ids, query=cleaned or q, limit=limit, tags=tags)
    try:
        from services.magma_retrieval import adaptive_graph_retrieve
        hits = data.get("results", [])
        if hits:
            magma = await run_blocking(
                adaptive_graph_retrieve, cleaned or q, wikis, limit, 2, hits
            )
            data["magma_intent"] = magma.get("intent")
            data["magma_neighbors"] = magma.get("neighbors", [])
    except Exception:
        pass
    await _audit(
        "matrix_search",
        f"Matrix-Suche '{cleaned or q}' in '{wikis}' – {len(data.get('results', []))} Treffer",
        user,
        request,
    )
    return data


@router.post("/search")
async def matrix_search_post(
    request: Request,
    payload: SearchQuery,
    user: dict = Depends(get_api_user),
) -> dict:
    if len(payload.query.strip()) < 2:
        raise HTTPException(status_code=400, detail="Suchbegriff zu kurz (min. 2 Zeichen)")
    searcher = MatrixSearcher()
    wiki_ids = ["all"] if "all" in payload.wikis else payload.wikis
    data = await searcher.search(
        wiki_ids=wiki_ids,
        query=payload.query,
        limit=payload.limit,
        tags=payload.tags,
    )
    try:
        from services.magma_retrieval import adaptive_graph_retrieve
        hits = data.get("results", [])
        if hits:
            wiki_scope = "all" if "all" in payload.wikis else ",".join(payload.wikis)
            magma = await run_blocking(
                adaptive_graph_retrieve, payload.query, wiki_scope, payload.limit, 2, hits
            )
            data["magma_intent"] = magma.get("intent")
            data["magma_neighbors"] = magma.get("neighbors", [])
    except Exception:
        pass
    await _audit(
        "matrix_search",
        f"Matrix-Suche '{payload.query}' in '{','.join(payload.wikis)}' – {len(data.get('results', []))} Treffer",
        user,
        request,
    )
    return data


@router.post("/ingest", status_code=202)
async def matrix_ingest(
    request: Request,
    payload: IngestPayload,
    user: dict = Depends(get_api_user),
) -> dict:
    indexer = _get_indexer(request)
    if not payload.doc_id:
        raise HTTPException(status_code=400, detail="doc_id ist erforderlich")
    content = await run_blocking(_content_with_sources, payload)
    accepted = await indexer.index_document_async(
        wiki_id=payload.wiki_id,
        doc_id=payload.doc_id,
        title=payload.title,
        content=content,
        tags=payload.tags,
        md_path=payload.md_path,
        doc_type=payload.doc_type,
    )
    if not accepted:
        raise HTTPException(status_code=503, detail="Matrix-Index nicht aktiv")
    await _audit(
        "matrix_ingest",
        f"Matrix-Ingest '{payload.doc_id}' in Wiki '{payload.wiki_id}'",
        user,
        request,
    )
    return {"accepted": True, "doc_id": payload.doc_id, "wiki_id": payload.wiki_id}


@router.post("/ingest/bulk", status_code=202)
async def matrix_ingest_bulk(
    request: Request,
    payloads: list[IngestPayload],
    user: dict = Depends(get_api_user),
) -> dict:
    indexer = _get_indexer(request)
    if not payloads:
        raise HTTPException(status_code=400, detail="Leere Bulk-Anfrage")
    try:
        contents = await run_bounded_parallel(_content_with_sources, payloads)
    except HTTPException as exc:
        raise HTTPException(
            status_code=400,
            detail={"message": exc.detail, "requirement": "Every Matrix document must include one or more verifiable sources."},
        ) from exc
    accepted = 0
    for payload, content in zip(payloads, contents):
        if not payload.doc_id:
            continue
        if await indexer.index_document_async(
            wiki_id=payload.wiki_id,
            doc_id=payload.doc_id,
            title=payload.title,
            content=content,
            tags=payload.tags,
            md_path=payload.md_path,
            doc_type=payload.doc_type,
        ):
            accepted += 1
    await _audit(
        "matrix_bulk_ingest",
        f"Matrix-Bulk-Ingest: {accepted}/{len(payloads)} Dokumente angenommen",
        user,
        request,
    )
    return {"accepted": accepted, "total": len(payloads)}


@router.delete("/document/{wiki_id}/{doc_id:path}")
async def matrix_delete_document(
    request: Request,
    wiki_id: str,
    doc_id: str,
    admin: dict = Depends(require_api_admin),
) -> dict:
    indexer = _get_indexer(request)
    await indexer.remove_document_async(wiki_id, doc_id)
    await _audit(
        "matrix_document_delete",
        f"Matrix-Dokument '{doc_id}' in Wiki '{wiki_id}' entfernt",
        admin,
        request,
    )
    return {"removed": True, "doc_id": doc_id, "wiki_id": wiki_id}


@router.get("/stats")
async def matrix_stats(
    request: Request,
    user: dict = Depends(get_api_user),
) -> dict:
    indexer = getattr(request.app.state, "matrix_indexer", None)
    # The searcher stats below already scan every shard. Skip the duplicate
    # filesystem walk here while retaining queue and registry statistics.
    searcher = MatrixSearcher()
    from services.matrix_searcher import get_ram_cache_stats
    indexer_stats, searcher_stats, ram_cache_stats, cfg = await asyncio.gather(
        run_blocking(indexer.get_stats, include_shards=False)
        if indexer is not None else asyncio.sleep(0, result={}),
        run_blocking(searcher.get_stats),
        run_blocking(get_ram_cache_stats),
        run_blocking(load_app_config),
    )
    if indexer is not None:
        indexer_stats["shard_count"] = searcher_stats["shard_count"]
        indexer_stats["total_size_bytes"] = searcher_stats["total_size_bytes"]

    # Zähle alle indizierten Dokumente aus der Registry
    indexed_doc_count = 0
    try:
        reg_path = searcher.data_root / "registry.db"
        if await run_blocking(reg_path.exists):
            def _count_indexed_docs() -> int:
                with closing(sqlite3.connect(str(reg_path), timeout=5)) as conn:
                    cur = conn.execute("SELECT COUNT(*) FROM doc_registry")
                    return cur.fetchone()[0]
            indexed_doc_count = await run_blocking(_count_indexed_docs)
    except Exception as exc:
        log.debug("Registry-Count fehlgeschlagen: %s", exc)

    indexer_stats["indexed"] = indexed_doc_count

    matrix_cfg = dict(cfg.get("matrix", {}))
    matrix_cfg["enable_matrix"] = cfg.get("enable_matrix", True)
    matrix_cfg["ram_cache_ttl_seconds"] = int(cfg.get("ram_cache_ttl_seconds", 18000))

    combined = {**indexer_stats, **searcher_stats}
    combined["indexer"] = indexer_stats
    combined["searcher"] = searcher_stats
    combined["enabled"] = indexer is not None
    registry_exists = bool(indexer is not None and await run_blocking(indexer._registry_path.exists))
    health_ok, health_state = _matrix_health(
        enabled=indexer is not None,
        registry_exists=registry_exists,
        indexed=indexed_doc_count,
        queued=int(indexer_stats.get("queue_size", 0) or 0),
        errors=int(indexer_stats.get("errors", 0) or 0),
    )
    combined["healthy"] = health_ok
    combined["health_state"] = health_state
    combined["config"] = matrix_cfg
    combined["ram_cache"] = ram_cache_stats
    combined["bloom_backfill"] = getattr(
        request.app.state, "matrix_bloom_backfill",
        {"state": "idle", "total": 0, "done": 0, "built": 0, "skipped": 0, "failed": 0},
    )
    rebuild = getattr(request.app.state, "matrix_rebuild", None)
    if rebuild:
        combined["rebuild"] = rebuild
    else:
        combined["rebuild"] = {"state": "idle", "wiki_id": "", "total": 0, "done": 0, "current": ""}
    return combined




@router.get("/health")
async def matrix_health(
    request: Request,
    user: dict = Depends(get_api_user),
) -> dict:
    indexer = getattr(request.app.state, "matrix_indexer", None)
    healthy = False
    registry_exists = False
    registry_rows = 0
    shard_readable = False
    try:
        if indexer is not None:
            def _probe_matrix() -> tuple[bool, int, bool, bool]:
                registry_path = indexer._registry_path
                if not registry_path.exists():
                    return False, 0, False, False
                with closing(sqlite3.connect(str(registry_path), timeout=5)) as conn:
                    row_count = conn.execute("SELECT COUNT(*) FROM doc_registry").fetchone()[0]
                shards = list(indexer.data_root.glob("*_shard_*.db"))
                readable = False
                if shards:
                    with closing(sqlite3.connect(str(shards[0]), timeout=5)) as conn:
                        conn.execute("SELECT COUNT(*) FROM docs").fetchone()
                    readable = True
                return True, row_count, readable, row_count >= 0 and (not shards or readable)

            registry_exists, registry_rows, shard_readable, healthy = await run_blocking(_probe_matrix)
    except Exception as exc:
        log.warning("Matrix-Health-Check Fehler: %s", exc)
    return {
        "status": "ok" if healthy else "degraded",
        "healthy": healthy,
        "registry_exists": registry_exists,
        "registry_rows": registry_rows,
        "shard_readable": shard_readable,
    }


@router.post("/rebuild", status_code=202)
async def matrix_rebuild(
    request: Request,
    background_tasks: BackgroundTasks,
    wiki_id: str = "all",
    admin: dict = Depends(require_api_admin),
) -> dict:
    indexer = getattr(request.app.state, "matrix_indexer", None)
    if indexer is None:
        raise HTTPException(status_code=503, detail="Matrix-Index nicht aktiv")
    background_tasks.add_task(_rebuild_index_async, wiki_id, request.app.state)
    await _audit(
        "matrix_rebuild",
        f"Matrix-Index-Rebuild für Wiki '{wiki_id}' gestartet",
        admin,
        request,
    )
    return {"started": True, "wiki_id": wiki_id}


@router.post("/prune")
async def matrix_prune(
    request: Request,
    admin: dict = Depends(require_api_admin),
) -> dict:
    indexer = getattr(request.app.state, "matrix_indexer", None)
    if indexer is None:
        raise HTTPException(status_code=503, detail="Matrix-Index nicht aktiv")
    registry_path = indexer._registry_path
    if not await run_blocking(registry_path.exists):
        return {"removed": 0, "reason": "registry fehlt"}
    removed = 0
    try:
        def _prune_registry() -> tuple[int, list[tuple[str, str]]]:
            removed_rows: list[tuple[str, str]] = []
            with closing(sqlite3.connect(str(registry_path), timeout=10)) as conn:
                rows = conn.execute(
                    "SELECT doc_id, wiki_id, md_path FROM doc_registry"
                ).fetchall()
                for doc_id, wiki_id, md_path in rows:
                    if not (WIKIS_ROOT / wiki_id / md_path).exists():
                        conn.execute("DELETE FROM doc_registry WHERE wiki_id = ? AND doc_id = ?", (wiki_id, doc_id))
                        removed_rows.append((wiki_id, doc_id))
                conn.commit()
            return len(removed_rows), removed_rows

        removed, removed_rows = await run_blocking(_prune_registry)
        for wiki_id, doc_id in removed_rows:
            await indexer.remove_document_async(wiki_id, doc_id)
        if removed:
            await indexer._write_queue.join()
    except Exception as exc:
        log.warning("Prune Fehler: %s", exc)
    await _audit(
        "matrix_prune",
        f"Matrix-Prune: {removed} verwaiste Einträge entfernt",
        admin,
        request,
    )
    return {"removed": removed}
