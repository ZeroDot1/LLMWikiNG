# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Lint / Gesundheitscheck des Wikis.

Portiert aus llmWiki.py (lint_dashboard + settings health check). Liefert
eine strukturierte Ergebnismenge, die sowohl in /lint als auch in /settings
angezeigt wird.
"""

from collections import deque
import re

from core.config import WIKI_DIR, RAW_DIR, wiki_path
from services.tags import extract_tags
from services.wiki import (
    get_all_wiki_pages,
    extract_links_from_content,
    SYSTEM_PAGES,
)
from services.okf import validate_concept, validate_index, validate_log

_MAX_LINK_SUGGESTIONS = 5000


def _strip_code_blocks(text: str, strip_inline: bool = True) -> str:
    """Remove fenced code blocks (and optionally inline code) before link scanning."""
    cleaned = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    if strip_inline:
        cleaned = re.sub(r"`[^`\n]+`", "", cleaned)
    return cleaned


def _find_link_suggestions(orphans: list[dict], pages: list[dict], contents: dict[str, str]) -> tuple[list[dict], bool]:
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
        content = contents.get(page["slug"], "")
        body = re.sub(r"^---.*?---\s*", "", content, flags=re.DOTALL).lower()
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


def run_lint(wiki: str = "main") -> dict:
    orphans: list[dict] = []
    missing_pages: list[dict] = []
    stale_pages: list[dict] = []
    missing_raw_files: list[dict] = []
    changed_raw_sources: list[dict] = []
    missing_type: list[dict] = []
    broken_links: list[dict] = []
    no_tags: list[dict] = []
    okf_format_issues: list[dict] = []
    short_pages: list[dict] = []
    link_suggestions: list[dict] = []
    issue_count = 0

    root = wiki_path(wiki)
    if not root.exists():
        return {
            "orphans": orphans,
            "missing": missing_pages,
            "stale": stale_pages,
            "missing_raw": missing_raw_files,
            "changed_sources": changed_raw_sources,
            "missing_type": missing_type,
            "broken_links": broken_links,
            "no_tags": no_tags,
            "okf_format_issues": okf_format_issues,
            "short_pages": short_pages,
            "link_suggestions": link_suggestions,
            "issue_count": issue_count,
        }

    pages = get_all_wiki_pages(wiki)
    all_slugs = {p["slug"] for p in pages}
    contents: dict[str, str] = {}
    for page in pages:
        try:
            contents[page["slug"]] = (root / f"{page['slug']}.md").read_text(
                encoding="utf-8", errors="replace"
            )
        except OSError:
            continue

    # 1. Orphans (keine Rückverweise).  Build the backlink set once instead
    # of rescanning every page for every candidate orphan.
    backlinks: set[str] = set()
    for source in pages:
        try:
            for target in extract_links_from_content(contents.get(source["slug"], "")):
                if target != source["slug"]:
                    backlinks.add(target)
        except OSError:
            continue

    for p in pages:
        if p["slug"] in SYSTEM_PAGES:
            continue
        if p["slug"] not in backlinks:
            # Advisory only: orphans do not block knowledge readiness.
            orphans.append(p)

    # 2. Fehlende verlinkte Seiten
    missing_map: dict[str, dict] = {}
    for p in pages:
        try:
            content = _strip_code_blocks(contents[p["slug"]])
            refs = extract_links_from_content(content)
            for target_slug in refs:
                if target_slug and target_slug not in all_slugs and target_slug not in SYSTEM_PAGES:
                    if target_slug not in missing_map:
                        missing_map[target_slug] = {
                            "title": target_slug.replace("-", " ").title(),
                            "sources": set(),
                        }
                    missing_map[target_slug]["sources"].add((p["title"], p["slug"]))
        except KeyError:
            continue

    for ref_slug, info in missing_map.items():
        sources_list = sorted(info["sources"])
        missing_pages.append({
            "slug": ref_slug,
            "title": info["title"],
            "sources": sources_list,
            "count": len(sources_list),
        })
        issue_count += 1

    # 3. Veraltete Seiten (Top 5 älteste)
    for p in pages:
        if p["slug"] in SYSTEM_PAGES:
            continue
        file_path = root / f"{p['slug']}.md"
        if file_path.exists():
            try:
                from datetime import datetime, UTC

                stat = file_path.stat()
                stale_pages.append({
                    "slug": p["slug"],
                    "title": p["title"],
                    "mtime_formatted": datetime.fromtimestamp(stat.st_mtime, tz=UTC).strftime("%Y-%m-%d"),
                    "mtime": stat.st_mtime,
                })
            except OSError:
                continue
    stale_pages.sort(key=lambda x: x["mtime"])
    stale_pages = stale_pages[:5]

    # 4. Fehlende Rohquellen
    for p in pages:
        try:
            content = _strip_code_blocks(contents[p["slug"]], strip_inline=False)
            raw_matches = re.findall(r"\*\*Quelle:\*\*\s*`([^`]+)`", content)
            for raw_file in raw_matches:
                raw_file = raw_file.strip()
                if not raw_file or raw_file.startswith(("http://", "https://")):
                    continue
                raw_exists = (RAW_DIR / wiki / raw_file).exists() or (RAW_DIR / raw_file).exists()
                if not raw_exists:
                    missing_raw_files.append({
                        "page_title": p["title"],
                        "page_slug": p["slug"],
                        "raw_file": raw_file,
                    })
                    issue_count += 1
        except KeyError:
            continue

    # 4b. Quellen, die nach dem Ingest verändert wurden
    from services.quality import stale_sources
    for p in pages:
        try:
            for source in stale_sources(contents[p["slug"]]):
                changed_raw_sources.append({"page_title": p["title"], "page_slug": p["slug"], **source})
                issue_count += 1
        except OSError:
            pass

    # 5. OKF concepts require a type; tags are optional in v0.2.
    for p in pages:
        if p["slug"] in SYSTEM_PAGES:
            continue
        try:
            content = contents[p["slug"]]
            validation_errors = validate_concept(content)
            missing_type_error = "missing required frontmatter field: type"
            has_missing_type = missing_type_error in validation_errors
            if has_missing_type:
                missing_type.append(p)
                issue_count += 1
                validation_errors.remove(missing_type_error)
            has_tags = bool(extract_tags(content))
            if not has_tags:
                no_tags.append(p)
            if validation_errors:
                okf_format_issues.append({
                    "file": p.get("path", p["filename"]),
                    "slug": p["slug"],
                    "title": p["title"],
                    "errors": validation_errors,
                })
                issue_count += len(validation_errors)
        except KeyError:
            continue

    # Reserved bundle files are not concept documents, so validate them with
    # their own OKF v0.2 contracts. The app creates system files at the root;
    # walking nested indexes/logs also catches manually authored bundles.
    try:
        reserved_files = (path for path in root.rglob("*.md") if path.stem in {"index", "log"})
        for path in reserved_files:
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

    # 6. Defekte absolute/relative Markdown-Links und Wortanzahl-Check
    for p in pages:
        if p["slug"] in SYSTEM_PAGES:
            continue
        try:
            content = contents[p["slug"]]
            body = re.sub(r"^---.*?---\s*", "", content, flags=re.DOTALL)
            
            # Wortanzahl (Advisory only: short pages do not block readiness)
            words_count = len(body.split())
            if words_count < 100:
                short_pages.append({
                    "title": p["title"],
                    "slug": p["slug"],
                    "words": words_count,
                })

            for match in re.finditer(r"\[.*?\]\(((?:\.|/)[^)]*?\.md)\)", _strip_code_blocks(body)):
                target = match.group(1)
                clean = target.lstrip("/")
                clean = re.sub(r"^\./", "", clean)
                clean = re.sub(r"\.md$", "", clean).lower()
                clean = clean.replace(" ", "-").replace("_", "-")
                if clean not in all_slugs and clean not in SYSTEM_PAGES:
                    broken_links.append({
                        "page_title": p["title"],
                        "page_slug": p["slug"],
                        "target": target,
                    })
                    issue_count += 1
        except KeyError:
            continue

    # 7. Querverlinkungen vorschlagen (für verwaiste Seiten). Match all
    # orphan titles in one pass rather than rescanning every page per orphan.
    link_suggestions, link_suggestions_truncated = _find_link_suggestions(
        orphans, pages, contents
    )

    return {
        "orphans": orphans,
        "missing": missing_pages,
        "stale": stale_pages,
        "missing_raw": missing_raw_files,
        "changed_sources": changed_raw_sources,
        "missing_type": missing_type,
        "broken_links": broken_links,
        "no_tags": no_tags,
        "okf_format_issues": okf_format_issues,
        "short_pages": short_pages,
        "link_suggestions": link_suggestions,
        "link_suggestions_truncated": link_suggestions_truncated,
        "issue_count": issue_count,
    }
