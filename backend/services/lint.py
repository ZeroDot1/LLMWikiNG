# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Lint / Gesundheitscheck des Wikis.

Portiert aus llmWiki.py (lint_dashboard + settings health check). Liefert
eine strukturierte Ergebnismenge, die sowohl in /lint als auch in /settings
angezeigt wird.
"""

from collections import deque
from pathlib import Path
import re

from core.config import WIKI_DIR, RAW_DIR, wiki_path
from services.tags import extract_tags
from services.wiki import (
    scan_wiki_pages,
    extract_link_paths_from_content,
    strip_markdown_code as _strip_code_blocks,
    SYSTEM_PAGES,
)
from services.okf import validate_concept, validate_index, validate_log

_MAX_LINK_SUGGESTIONS = 5000


def _find_link_suggestions(
    orphans: list[dict],
    pages: list[dict],
    contents: dict[str, str] | None = None,
    root: Path | None = None,
) -> tuple[list[dict], bool]:
    """Find orphan-title mentions in one corpus pass with bounded output.

    The previous nested loop searched every page body once per orphan page,
    making lint work proportional to pages squared. Aho-Corasick matching
    scans the corpus once and stores only a bounded number of suggestions.
    """
    nodes: list[dict] = [{"next": {}, "fail": 0, "outputs": [], "output_link": 0}]
    orphan_by_index: list[dict] = []
    for orphan in orphans:
        needle = orphan["title"].lower()
        if not needle:
            continue
        state = 0
        for char in needle:
            next_state = nodes[state]["next"].get(char)
            if next_state is None:
                next_state = len(nodes)
                nodes[state]["next"][char] = next_state
                nodes.append({"next": {}, "fail": 0, "outputs": [], "output_link": 0})
            state = next_state
        orphan_index = len(orphan_by_index)
        orphan_by_index.append(orphan)
        nodes[state]["outputs"].append(orphan_index)

    queue: deque[int] = deque()
    for child in nodes[0]["next"].values():
        queue.append(child)

    while queue:
        parent = queue.popleft()
        for char, child in nodes[parent]["next"].items():
            failure = nodes[parent]["fail"]
            while failure and char not in nodes[failure]["next"]:
                failure = nodes[failure]["fail"]
            failure = nodes[failure]["next"].get(char, 0)
            nodes[child]["fail"] = failure
            nodes[child]["output_link"] = (
                failure if nodes[failure]["outputs"] else nodes[failure]["output_link"]
            )
            queue.append(child)

    page_order = {page["slug"]: index for index, page in enumerate(pages)}
    found: set[tuple[int, int]] = set()
    truncated = False
    for page in pages:
        if page["slug"] in SYSTEM_PAGES:
            continue
        if contents is None:
            if root is None:
                raise ValueError("root is required when page contents are streamed")
            try:
                content = (root / page.get("bundle_path", f"{page['slug']}.md")).read_text(
                    encoding="utf-8", errors="replace"
                )
            except OSError:
                continue
        else:
            content = contents.get(page["slug"], "")
        body = _strip_code_blocks(
            re.sub(r"^---.*?---\s*", "", content, flags=re.DOTALL)
        ).lower()
        state = 0
        page_matches: set[int] = set()
        for char in body:
            while state and char not in nodes[state]["next"]:
                state = nodes[state]["fail"]
            state = nodes[state]["next"].get(char, 0)
            output_state = state
            while output_state:
                for orphan_index in nodes[output_state]["outputs"]:
                    orphan = orphan_by_index[orphan_index]
                    if orphan["slug"] != page["slug"] and orphan_index not in page_matches:
                        if len(found) >= _MAX_LINK_SUGGESTIONS:
                            truncated = True
                            break
                        found.add((orphan_index, page_order[page["slug"]]))
                        page_matches.add(orphan_index)
                if truncated:
                    break
                output_state = nodes[output_state]["output_link"]
            if truncated:
                break
        if truncated:
            break

    ordered = sorted(found)
    suggestions = []
    for orphan_index, page_index in ordered:
        orphan = orphan_by_index[orphan_index]
        page = pages[page_index]
        suggestions.append({
            "from_title": page["title"],
            "from_slug": page["slug"],
            "to_title": orphan["title"],
            "to_slug": orphan["slug"],
            "keyword": orphan["title"],
        })
    return suggestions, truncated


def run_lint(wiki: str = "main", *, include_summary: bool = False) -> dict:
    orphans: list[dict] = []
    missing_pages: list[dict] = []
    stale_pages: list[dict] = []
    missing_raw_files: list[dict] = []
    changed_raw_sources: list[dict] = []
    outdated_citations: list[dict] = []
    missing_type: list[dict] = []
    broken_links: list[dict] = []
    no_tags: list[dict] = []
    okf_format_issues: list[dict] = []
    short_pages: list[dict] = []
    link_suggestions: list[dict] = []
    issue_count = 0
    concept_count = 0

    root = wiki_path(wiki)
    empty_result = {
        "orphans": orphans,
        "missing": missing_pages,
        "stale": stale_pages,
        "missing_raw": missing_raw_files,
        "changed_sources": changed_raw_sources,
        "outdated_citations": outdated_citations,
        "missing_type": missing_type,
        "broken_links": broken_links,
        "no_tags": no_tags,
        "okf_format_issues": okf_format_issues,
        "short_pages": short_pages,
        "link_suggestions": link_suggestions,
        "link_suggestions_truncated": False,
        "issue_count": issue_count,
    }
    if not root.exists():
        if include_summary:
            empty_result["concept_count"] = 0
        return empty_result

    # Keep only catalog metadata and findings in memory. The former lint path
    # retained every page body at once, making peak RAM scale with corpus bytes.
    all_slugs: set[str] = set()
    all_bundle_paths: set[str] = set()
    slug_by_bundle_path: dict[str, str] = {}
    backlinks: set[str] = set()
    references_by_page: dict[str, list[str]] = {}
    broken_candidates: list[tuple[dict, str, str]] = []
    from datetime import UTC, datetime
    from services.quality import stale_sources
    from services.source_freshness import find_outdated_sources, latest_source_versions
    source_version_index = latest_source_versions(wiki)

    def inspect_page(page: dict, content: str) -> None:
        nonlocal issue_count, concept_count
        slug = page["slug"]
        all_slugs.add(slug)
        all_bundle_paths.add(page.get("bundle_path", f"{slug}.md"))
        slug_by_bundle_path[page.get("bundle_path", f"{slug}.md")] = slug
        if slug in SYSTEM_PAGES:
            return

        clean_body = re.sub(r"^---.*?---\s*", "", content, flags=re.DOTALL)
        link_scan = _strip_code_blocks(clean_body)
        bundle_path = page.get("bundle_path", f"{slug}.md")
        refs = extract_link_paths_from_content(link_scan, bundle_path, bundle_root=root)
        references_by_page[bundle_path] = refs

        from services.okf import resolve_bundle_reference
        for match in re.finditer(r"\[.*?\]\(([^)]*?\.md)(?:#[^)]*)?\)", link_scan):
            target = match.group(1)
            resolved = resolve_bundle_reference(target, bundle_path, bundle_root=root)
            if resolved:
                broken_candidates.append((page, target, resolved))

        # Page metadata already contains mtime from the scan, so avoid another
        # exists()+stat() pair per page (especially costly on network storage).
        file_mtime = float(page.get("mtime") or 0)
        if file_mtime:
            stale_pages.append({
                "slug": slug,
                "title": page["title"],
                "mtime_formatted": datetime.fromtimestamp(file_mtime, tz=UTC).strftime("%Y-%m-%d"),
                "mtime": file_mtime,
            })

        raw_body = _strip_code_blocks(clean_body, strip_inline=False)
        for raw_match in re.finditer(r"\*\*Quelle:\*\*\s*`([^`]+)`", raw_body):
            raw_file = raw_match.group(1).strip()
            if not raw_file or raw_file.startswith(("http://", "https://")):
                continue
            if not (RAW_DIR / wiki / raw_file).exists() and not (RAW_DIR / raw_file).exists():
                missing_raw_files.append({"page_title": page["title"], "page_slug": slug, "raw_file": raw_file})
                issue_count += 1

        for source in stale_sources(content):
            changed_raw_sources.append({"page_title": page["title"], "page_slug": slug, **source})
            issue_count += 1

        for source in find_outdated_sources(
            wiki, slug, content, version_index=source_version_index,
        ):
            outdated_citations.append({"page_title": page["title"], "page_slug": slug, **source})
            issue_count += 1

        validation_errors = validate_concept(content)
        missing_type_error = "missing required frontmatter field: type"
        if missing_type_error not in validation_errors and not any(
            error.startswith("invalid YAML frontmatter:") for error in validation_errors
        ):
            concept_count += 1
        if missing_type_error in validation_errors:
            missing_type.append(page)
            issue_count += 1
            validation_errors.remove(missing_type_error)
        if not extract_tags(content):
            no_tags.append(page)
        if validation_errors:
            okf_format_issues.append({
                "file": page.get("path", page["filename"]),
                "slug": slug,
                "title": page["title"],
                "errors": validation_errors,
            })
            issue_count += len(validation_errors)

        words_count = sum(1 for _ in re.finditer(r"\S+", clean_body))
        if words_count < 100:
            short_pages.append({"title": page["title"], "slug": slug, "words": words_count})

    pages = scan_wiki_pages(
        wiki, on_page_content=inspect_page, include_non_concepts=True
    )
    for source_path, refs in references_by_page.items():
        backlinks.update(
            slug_by_bundle_path[target]
            for target in refs
            if target in slug_by_bundle_path and slug_by_bundle_path[target] != source_path
        )

    # Resolve links after the scan has collected the complete slug set.
    missing_map: dict[str, dict] = {}
    for page in pages:
        slug = page["slug"]
        if slug in SYSTEM_PAGES:
            continue
        for target_slug in references_by_page.get(page.get("bundle_path", f"{slug}.md"), ()):
            if target_slug and target_slug not in all_bundle_paths and target_slug not in all_slugs and target_slug not in SYSTEM_PAGES:
                entry = missing_map.setdefault(target_slug, {
                    "title": target_slug.removesuffix(".md").replace("/", " / ").replace("-", " ").title(),
                    "sources": set(),
                })
                entry["sources"].add((page["title"], slug))

    for ref_slug, info in missing_map.items():
        sources_list = sorted(info["sources"])
        missing_pages.append({"slug": ref_slug.removesuffix(".md"), "title": info["title"], "sources": sources_list, "count": len(sources_list)})
        issue_count += 1

    for page, target, clean in broken_candidates:
        if clean not in all_bundle_paths and clean.removesuffix(".md") not in all_slugs and clean not in SYSTEM_PAGES:
            broken_links.append({"page_title": page["title"], "page_slug": page["slug"], "target": target})
            issue_count += 1

    stale_pages.sort(key=lambda item: item["mtime"])
    stale_pages = stale_pages[:5]
    for page in pages:
        if page["slug"] not in SYSTEM_PAGES and page["slug"] not in backlinks:
            # Advisory only: orphans do not block knowledge readiness.
            orphans.append(page)

    # Reserved bundle files are not concept documents, so validate their own
    # OKF v0.3 contracts. This also covers nested bundle indexes and logs.
    try:
        from core.paths import is_safe_bundle_file

        for path in root.rglob("*.md"):
            if not is_safe_bundle_file(path, root):
                continue
            if path.stem not in {"index", "log"}:
                continue
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            errors = validate_index(content, is_bundle_root=path.parent == root) if path.stem == "index" else validate_log(content)
            if errors:
                rel_path = path.relative_to(root).as_posix()
                okf_format_issues.append({"file": rel_path, "slug": path.stem, "title": path.stem, "errors": errors})
                issue_count += len(errors)
    except OSError:
        pass

    # Link suggestions need orphan titles first, so scan bodies a second time
    # one file at a time instead of retaining the entire corpus.
    link_suggestions, link_suggestions_truncated = _find_link_suggestions(
        orphans, pages, root=root
    )

    connectivity = get_wiki_connectivity(wiki, record_delta=True)
    result = {
        "orphans": orphans,
        "missing": missing_pages,
        "stale": stale_pages,
        "missing_raw": missing_raw_files,
        "changed_sources": changed_raw_sources,
        "outdated_citations": outdated_citations,
        "missing_type": missing_type,
        "broken_links": broken_links,
        "no_tags": no_tags,
        "okf_format_issues": okf_format_issues,
        "short_pages": short_pages,
        "link_suggestions": link_suggestions,
        "link_suggestions_truncated": link_suggestions_truncated,
        "issue_count": issue_count,
        "components_count": connectivity["components_count"],
        "giant_component_size": connectivity["giant_component_size"],
        "giant_component_pct": connectivity["giant_component_pct"],
        "orphan_pct": connectivity["orphan_pct"],
        "connectivity": connectivity,
    }
    if include_summary:
        result["concept_count"] = concept_count
    return result


def suggest_missing_wikilinks(
    content: str,
    known_pages: dict[str, str],
    current_slug: str = "",
    limit: int = 20,
) -> list[dict[str, str]]:
    """Find unlinked mentions of known page titles in Markdown content."""
    if not content or not known_pages or limit <= 0:
        return []
    stripped = re.sub(r"```[\s\S]*?```", " ", content)
    stripped = re.sub(r"\[\[[^\]]+\]\]", " ", stripped)
    suggestions: list[dict[str, str]] = []
    for slug, title in sorted(known_pages.items()):
        if not slug or slug == current_slug or not title or len(title.strip()) < 4:
            continue
        clean_title = title.strip()
        if re.search(rf"(?<!\w){re.escape(clean_title)}(?!\w)", stripped, re.IGNORECASE):
            suggestions.append({
                "slug": slug,
                "title": clean_title,
                "suggested_link": f"[[{slug}|{clean_title}]]",
            })
            if len(suggestions) >= limit:
                break
    return suggestions


def compute_lint_health_score(report: dict) -> int:
    """Compute a deterministic 0-100 health score from a wiki lint report."""
    broken = len(report.get("broken_links", []))
    orphans = len(report.get("orphan_pages", []))
    no_sources = len(report.get("pages_without_sources", []))
    incomplete = len(report.get("incomplete_pages", []))
    penalty = broken * 5 + orphans * 3 + no_sources * 4 + incomplete * 2
    return max(0, 100 - penalty)


def compute_graph_connectivity(
    slugs: set[str],
    undirected_edges: list[tuple[str, str]],
) -> dict:
    """Compute connected components, giant component share, and orphan rate via BFS."""
    from collections import deque

    total = len(slugs)
    if total == 0:
        return {
            "components_count": 0,
            "giant_component_size": 0,
            "giant_component_pct": 0.0,
            "orphan_pct": 0.0,
        }

    adj: dict[str, set[str]] = {s: set() for s in slugs}
    for u, v in undirected_edges:
        if u in adj and v in adj and u != v:
            adj[u].add(v)
            adj[v].add(u)

    visited: set[str] = set()
    components_count = 0
    giant_size = 0
    orphan_count = sum(1 for s in slugs if not adj[s])

    for start in slugs:
        if start in visited:
            continue
        components_count += 1
        size = 0
        q: deque[str] = deque([start])
        visited.add(start)
        while q:
            cur = q.popleft()
            size += 1
            for nxt in adj[cur]:
                if nxt not in visited:
                    visited.add(nxt)
                    q.append(nxt)
        if size > giant_size:
            giant_size = size

    return {
        "components_count": components_count,
        "giant_component_size": giant_size,
        "giant_component_pct": round((giant_size / total) * 100.0, 1),
        "orphan_pct": round((orphan_count / total) * 100.0, 1),
    }


def get_wiki_connectivity(wiki: str = "main", *, record_delta: bool = False) -> dict:
    """Scan concept pages and wikilinks in a wiki and return connectivity metrics."""
    import json
    import re
    from core.config import DATA_DIR, WIKIS_ROOT, slugify_wiki
    from core.paths import is_safe_bundle_file
    system_stems = {"index", "log"}

    slug = slugify_wiki(wiki)
    root = WIKIS_ROOT / slug
    if not root.is_dir():
        return compute_graph_connectivity(set(), [])

    slugs: set[str] = set()
    raw_links: list[tuple[str, str]] = []
    for path in root.rglob("*.md"):
        if not is_safe_bundle_file(path, root):
            continue
        rel = path.relative_to(root)
        if any(part.startswith(".") for part in rel.parts) or path.stem in system_stems:
            continue
        page_slug = rel.with_suffix("").as_posix()
        slugs.add(page_slug)
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for target in re.findall(r"\[\[([^\]|#]+)", content):
            raw_links.append((page_slug, target.strip()))

    edges = [(u, v) for u, v in raw_links if v in slugs]
    metrics = compute_graph_connectivity(slugs, edges)
    if record_delta:
        snap_path = DATA_DIR / f".lint_connectivity_{slug}.json"
        prev = None
        try:
            if snap_path.is_file():
                prev = json.loads(snap_path.read_text(encoding="utf-8"))
        except Exception:
            prev = None
        if isinstance(prev, dict) and "giant_component_pct" in prev:
            metrics["giant_component_delta_pp"] = round(metrics["giant_component_pct"] - float(prev["giant_component_pct"]), 1)
            metrics["orphan_delta_pp"] = round(metrics["orphan_pct"] - float(prev["orphan_pct"]), 1)
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            snap_path.write_text(json.dumps(metrics), encoding="utf-8")
        except OSError:
            pass
    return metrics
