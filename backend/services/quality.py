# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Quality controls for source freshness, duplicate detection, usage, and readiness."""

import hashlib
import os
import json
import re
from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Iterable, Set
from datetime import datetime, UTC
from itertools import batched, chain, islice
from pathlib import Path
import threading

import yaml

from core.config import DATA_DIR, RAW_DIR, wiki_path, _atomic_write

_SOURCE_RE = re.compile(r"\*\*Quelle:\*\*\s*`([^`]+)`", re.IGNORECASE)
_WORD_RE = re.compile(r"[\wäöüß-]{3,}", re.IGNORECASE)
_USAGE_FILE = DATA_DIR / "usage.json"
_USAGE_LOCK = threading.RLock()
_SIMILARITY_CACHE_MAX_BYTES = max(4, int(os.environ.get("LLMWIKI_SIMILARITY_CACHE_MB", "32"))) * 1024 * 1024
_SIMILARITY_CACHE: OrderedDict[str, tuple[int, int, int, int, int, int, str, frozenset[str]]] = OrderedDict()
_SIMILARITY_CACHE_BYTES = 0
_SIMILARITY_CACHE_LOCK = threading.Lock()
_SIMILARITY_PARALLEL_THRESHOLD = 512
_SIMILARITY_BATCH_SIZE = 100
_SIMILARITY_WORKER_COUNT = min(12, max(4, os.cpu_count() or 4))
_SIMILARITY_WORKERS = ThreadPoolExecutor(
    max_workers=_SIMILARITY_WORKER_COUNT,
    thread_name_prefix="page-similarity",
)


def _sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _frontmatter(content: str) -> tuple[dict, str] | None:
    match = re.match(r"^---\s*\n(.*?)\n(?:---|\.\.\.)\s*\n", content, re.DOTALL)
    if not match:
        return None
    try:
        from services.okf import load_okf_yaml
        data = load_okf_yaml(match.group(1)) or {}
    except Exception:
        return None
    return data if isinstance(data, dict) else {}, content[match.end():]


def stamp_source_fingerprints(content: str) -> str:
    """Store hashes for referenced local raw sources in OKF frontmatter."""
    parsed = _frontmatter(content)
    if not parsed:
        return content
    metadata, body = parsed
    fingerprints: dict[str, str] = {}
    for source in sorted(set(_SOURCE_RE.findall(body))):
        candidate = (RAW_DIR / source).resolve()
        if candidate.is_relative_to(RAW_DIR.resolve()) and candidate.is_file():
            fingerprints[source] = _sha256(candidate)
    if not fingerprints:
        return content
    metadata["source_fingerprints"] = fingerprints
    return f"---\n{yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True)}---\n{body}"


def stale_sources(content: str) -> list[dict[str, str]]:
    """Return source files whose current hash differs from their ingested hash."""
    parsed = _frontmatter(content)
    if not parsed:
        return []
    fingerprints = parsed[0].get("source_fingerprints")
    if not isinstance(fingerprints, dict):
        return []
    stale: list[dict[str, str]] = []
    for source, expected in fingerprints.items():
        candidate = (RAW_DIR / str(source)).resolve()
        if candidate.is_relative_to(RAW_DIR.resolve()) and candidate.is_file():
            current = _sha256(candidate)
            if current != expected:
                stale.append({"source": str(source), "expected_hash": str(expected), "current_hash": current})
    return stale


def _tokens(value: str) -> set[str]:
    return set(_WORD_RE.findall(value.lower()))


def _page_similarity_tokens(path: Path) -> tuple[str, frozenset[str]]:
    """Return title and body tokens from a bounded metadata-aware cache."""
    global _SIMILARITY_CACHE_BYTES
    stat = path.stat()
    key = str(path)
    with _SIMILARITY_CACHE_LOCK:
        cached = _SIMILARITY_CACHE.get(key)
        if cached and cached[:5] == (
            stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size
        ):
            _SIMILARITY_CACHE.move_to_end(key)
            return cached[6], cached[7]

    text = path.read_text(encoding="utf-8", errors="replace")
    parsed = _frontmatter(text)
    title = str(parsed[0].get("title") or path.stem) if parsed else path.stem
    body = parsed[1] if parsed else text
    tokens = frozenset(_tokens(title + "\n" + body))
    # Approximate Python object overhead conservatively; the original body is
    # not retained, and unusually large token sets bypass the cache.
    weight = max(512, len(tokens) * 96 + len(title) * 4)
    if weight <= _SIMILARITY_CACHE_MAX_BYTES:
        with _SIMILARITY_CACHE_LOCK:
            previous = _SIMILARITY_CACHE.pop(key, None)
            if previous:
                _SIMILARITY_CACHE_BYTES -= previous[5]
            while _SIMILARITY_CACHE and _SIMILARITY_CACHE_BYTES + weight > _SIMILARITY_CACHE_MAX_BYTES:
                _, evicted = _SIMILARITY_CACHE.popitem(last=False)
                _SIMILARITY_CACHE_BYTES -= evicted[5]
            _SIMILARITY_CACHE[key] = (
                stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns,
                stat.st_size, weight, title, tokens,
            )
            _SIMILARITY_CACHE_BYTES += weight
    return title, tokens


def _score_similarity_batch(
    paths: Iterable[Path], incoming: Set[str], exclude_slug: str,
) -> list[dict[str, object]]:
    """Score one bounded page batch; shared token cache operations lock internally."""
    matches: list[dict[str, object]] = []
    for page in paths:
        if page.stem in {"index", "log", "ingestlater", exclude_slug}:
            continue
        try:
            existing_title, existing = _page_similarity_tokens(page)
        except OSError:
            continue
        union = incoming | existing
        score = len(incoming & existing) / len(union) if union else 0.0
        if score >= 0.72:
            matches.append({"slug": page.stem, "title": existing_title, "similarity": round(score, 3)})
    return matches


def find_similar_pages(wiki: str, title: str, content: str, exclude_slug: str = "") -> list[dict[str, object]]:
    """Find exact and high-overlap pages without an LLM or external service."""
    parsed_incoming = _frontmatter(content)
    incoming_body = parsed_incoming[1] if parsed_incoming else content
    incoming = _tokens(title + "\n" + incoming_body)
    if not incoming:
        return []
    matches: list[dict[str, object]] = []
    root = wiki_path(wiki, create=False)
    if not root.exists():
        return matches
    page_iter = iter(root.glob("*.md"))
    prefix = list(islice(page_iter, _SIMILARITY_PARALLEL_THRESHOLD + 1))
    if len(prefix) <= _SIMILARITY_PARALLEL_THRESHOLD:
        matches.extend(_score_similarity_batch(prefix, incoming, exclude_slug))
    else:
        # Keep at most four batches queued; both the executor and the
        # submitted work remain bounded across concurrent page creations.
        incoming_snapshot = frozenset(incoming)
        batches = batched(chain(prefix, page_iter), _SIMILARITY_BATCH_SIZE)
        pending = []
        for batch in batches:
            pending.append(_SIMILARITY_WORKERS.submit(
                _score_similarity_batch, list(batch), incoming_snapshot, exclude_slug,
            ))
            if len(pending) >= _SIMILARITY_WORKER_COUNT:
                matches.extend(pending.pop(0).result())
        for future in pending:
            matches.extend(future.result())
    return sorted(matches, key=lambda item: float(item["similarity"]), reverse=True)[:5]


def record_usage(wiki: str, slug: str, channel: str) -> None:
    """Record aggregate local page usage without storing request content."""
    with _USAGE_LOCK:
        try:
            data = json.loads(_USAGE_FILE.read_text(encoding="utf-8")) if _USAGE_FILE.exists() else {}
        except OSError, json.JSONDecodeError:
            data = {}
        key = f"{wiki}/{slug}"
        entry = data.get(key, {"wiki": wiki, "slug": slug, "reads": 0, "channels": {}})
        entry["reads"] += 1
        entry["channels"][channel] = entry["channels"].get(channel, 0) + 1
        entry["last_read"] = datetime.now(UTC).isoformat()
        data[key] = entry
        _atomic_write(_USAGE_FILE, json.dumps(data, indent=2, ensure_ascii=False))


def usage_summary(wiki: str = "") -> dict[str, object]:
    try:
        entries = json.loads(_USAGE_FILE.read_text(encoding="utf-8")) if _USAGE_FILE.exists() else {}
    except OSError, json.JSONDecodeError:
        entries = {}
    scope = "" if wiki in ("", "all", "__all__") else wiki
    values = [v for v in entries.values() if not scope or v.get("wiki") == scope]
    channels: Counter[str] = Counter()
    top_pages: list[dict] = []
    for value in values:
        ch = value.get("channels", {})
        channels.update(ch)
        top_pages.append({
            "wiki": value.get("wiki", ""),
            "slug": value.get("slug", ""),
            "reads": value.get("reads", 0),
            "mcp_reads": ch.get("mcp", 0) + ch.get("mcp-search", 0),
            "channels": ch,
            "last_read": value.get("last_read", ""),
        })
    top_pages.sort(key=lambda item: (-item["reads"], -item["mcp_reads"], item["slug"]))
    mcp_reads = channels.get("mcp", 0) + channels.get("mcp-search", 0)
    return {
        "pages_tracked": len(values),
        "total_reads": sum(v.get("reads", 0) for v in values),
        "mcp_reads": mcp_reads,
        "channels": dict(channels),
        "top_pages": top_pages[:10],
    }


def shutdown_similarity_workers() -> None:
    """Shut down similarity worker pool cleanly during ASGI teardown."""
    _SIMILARITY_WORKERS.shutdown(wait=False, cancel_futures=True)
