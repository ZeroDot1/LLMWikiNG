"""Open Knowledge Format (OKF) v0.3 helpers.

The implementation deliberately validates only the structural contract from
the specification. Producer-defined frontmatter extensions are preserved.
"""

from datetime import date, datetime, time, timezone, UTC
from copy import deepcopy
from functools import lru_cache
import posixpath
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import frontmatter
import yaml
from frontmatter.default_handlers import YAMLHandler


class _OKFLoader(yaml.SafeLoader):
    """PyYAML safe loader with YAML 1.2 core booleans/integers and duplicate checks."""


_OKFLoader.yaml_implicit_resolvers = deepcopy(yaml.SafeLoader.yaml_implicit_resolvers)
for _first, _resolvers in tuple(_OKFLoader.yaml_implicit_resolvers.items()):
    _OKFLoader.yaml_implicit_resolvers[_first] = [
        (_tag, _pattern) for _tag, _pattern in _resolvers
        if _tag not in {
            "tag:yaml.org,2002:bool", "tag:yaml.org,2002:int", "tag:yaml.org,2002:float",
            "tag:yaml.org,2002:merge", "tag:yaml.org,2002:value",
            # Timestamps are not part of YAML 1.2's Core Schema. OKF still
            # accepts explicit YAML-native timestamp tags and RFC 3339 strings.
            "tag:yaml.org,2002:timestamp",
        }
    ]
_OKFLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool",
    re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
    list("tTfF"),
)
_OKFLoader.add_implicit_resolver(
    "tag:yaml.org,2002:int",
    re.compile(r"^(?:[-+]?(?:0|[1-9](?:[0-9]|_[0-9])*)|0o[0-7](?:[0-7]|_[0-7])*|0x[0-9a-fA-F](?:[0-9a-fA-F]|_[0-9a-fA-F])*|0b[0-1](?:[0-1]|_[0-1])*)$"),
    list("-+0123456789"),
)
_OKFLoader.add_implicit_resolver(
    "tag:yaml.org,2002:float",
    re.compile(r"^(?:[-+]?(?:(?:[0-9][0-9_]*\.[0-9_]*|\.[0-9][0-9_]*|[0-9][0-9_]*)(?:[eE][-+]?[0-9]+)|(?:[0-9][0-9_]*\.[0-9_]*|\.[0-9][0-9_]*))|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$"),
    list("-+0123456789."),
)


def _construct_unique_mapping(loader: _OKFLoader, node, deep: bool = False):
    if not isinstance(node, yaml.MappingNode):
        raise yaml.constructor.ConstructorError(
            None, None, "expected a YAML mapping", node.start_mark,
        )
    loader.flatten_mapping(node)
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in mapping
        except TypeError as exc:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping", node.start_mark,
                "found an unhashable key", key_node.start_mark,
            ) from exc
        if duplicate:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping", node.start_mark,
                f"found duplicate key {key!r}", key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_OKFLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping,
)


def load_okf_yaml(text: str) -> Any:
    """Parse OKF YAML using YAML 1.2 core scalar rules and reject duplicate keys."""
    return yaml.load(text, Loader=_OKFLoader)


class _OKFYAMLHandler(YAMLHandler):
    FM_BOUNDARY = re.compile(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", re.DOTALL)

    def load(self, fm: str, **kwargs: object) -> Any:
        return load_okf_yaml(fm)


_OKF_YAML_HANDLER = _OKFYAMLHandler()


@lru_cache(maxsize=256)
def _bundle_version_from_index(index_path: str, mtime_ns: int) -> str | None:
    del mtime_ns
    try:
        text = Path(index_path).read_text(encoding="utf-8", errors="replace")
        post = load_okf_frontmatter(text)
        value = post.metadata.get("okf_version")
        return str(value) if value is not None else None
    except Exception:
        return None


def get_bundle_version(bundle_root) -> str | None:
    """Read the optional root index version without rejecting unknown versions."""
    if not bundle_root:
        return None
    index = Path(bundle_root) / "index.md"
    try:
        stat = index.stat()
    except OSError:
        return None
    return _bundle_version_from_index(str(index.resolve()), stat.st_mtime_ns)


def load_okf_frontmatter(text: str):
    """Parse a Markdown document with strict OKF delimiters and YAML semantics."""
    match = _OKFYAMLHandler.FM_BOUNDARY.match(text)
    if match is None:
        if text.startswith("---"):
            raise yaml.YAMLError("OKF frontmatter delimiters must be lines containing exactly ---")
        return frontmatter.Post(text, handler=_OKF_YAML_HANDLER)
    metadata = load_okf_yaml(match.group(1))
    if not isinstance(metadata, dict):
        raise yaml.YAMLError("OKF frontmatter must be a YAML mapping")
    # python-frontmatter's public parser removes blank lines immediately
    # following the closing delimiter; match that behavior for stable reads.
    body = text[match.end():].lstrip("\r\n")
    return frontmatter.Post(body, handler=_OKF_YAML_HANDLER, **metadata)


def preserve_existing_metadata(new_document: str, previous_document: str) -> str:
    """Keep omitted OKF metadata (including producer extensions) on updates.

    Values explicitly supplied by the new document win. Omitted mapping keys
    and omitted fields are retained recursively, including extension keys in
    source, verification, parameter, executor, and attester records.
    """
    new_match = _OKFYAMLHandler.FM_BOUNDARY.match(new_document)
    old_match = _OKFYAMLHandler.FM_BOUNDARY.match(previous_document)
    if not new_match or not old_match:
        return new_document
    try:
        new_metadata = load_okf_yaml(new_match.group(1))
        old_metadata = load_okf_yaml(old_match.group(1))
    except yaml.YAMLError:
        return new_document
    if not isinstance(new_metadata, dict) or not isinstance(old_metadata, dict):
        return new_document

    def merge_missing(old_value: Any, new_value: Any) -> Any:
        if isinstance(old_value, dict) and isinstance(new_value, dict):
            merged = dict(new_value)
            for key, old_child in old_value.items():
                merged[key] = (
                    merge_missing(old_child, merged[key]) if key in merged else old_child
                )
            return merged
        if isinstance(old_value, list) and isinstance(new_value, list):
            merged = list(new_value)
            old_by_identity = {
                (key, entry[key]): entry
                for entry in old_value if isinstance(entry, dict)
                for key in ("id", "name", "resource")
                if key in entry and entry[key] is not None
            }
            for index, entry in enumerate(merged):
                if not isinstance(entry, dict):
                    continue
                prior = next(
                    (old_by_identity[(key, entry[key])] for key in ("id", "name", "resource")
                     if key in entry and (key, entry[key]) in old_by_identity),
                    old_value[index] if index < len(old_value) and isinstance(old_value[index], dict) else {},
                )
                merged[index] = merge_missing(prior, entry)
            return merged
        return new_value

    merged_metadata = merge_missing(old_metadata, new_metadata)
    body = new_document[new_match.end():]
    serialized = yaml.safe_dump(merged_metadata, sort_keys=False, allow_unicode=True).rstrip()
    return f"---\n{serialized}\n---\n{body}"

OKF_VERSION = "0.3"
_RFC3339_DATETIME_RE = re.compile(
    r"\A\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})\Z"
)
_RFC3339_DATE_RE = re.compile(r"\A\d{4}-\d{2}-\d{2}\Z")


def resolve_bundle_reference(
    reference: str,
    source_path: str = "",
    *,
    bundle_root=None,
    bundle_version: str | None = None,
    allow_legacy_fallback: bool = False,
) -> str | None:
    """Resolve an OKF URI reference to a safe bundle-relative path."""
    if not isinstance(reference, str) or not reference:
        return None
    try:
        parsed = urlsplit(reference)
    except ValueError:
        # Malformed URI references are user-authored bundle data. Treat them
        # as unresolved diagnostics instead of letting a page render or lint
        # request fail with an exception (for example ``https://[``).
        return None
    if parsed.scheme or parsed.netloc:
        return None
    path = unquote(parsed.path)
    if not path:
        return None
    is_root_relative = path.startswith("/")
    if is_root_relative:
        candidate = posixpath.normpath(path.lstrip("/"))
    else:
        candidate = posixpath.normpath(posixpath.join(posixpath.dirname(source_path), path))
    if candidate in ("", ".", "..") or candidate.startswith("../") or candidate.startswith("/"):
        return None
    if not bundle_root:
        return candidate

    from pathlib import Path
    root = Path(bundle_root).resolve()
    if bundle_version is None:
        bundle_version = get_bundle_version(root)
    resolved = (root / candidate).resolve(strict=False)
    if not resolved.is_relative_to(root):
        return None

    # v0.2 and unversioned bundles may contain root-relative paths without '/'.
    if allow_legacy_fallback and not is_root_relative and bundle_version in (None, "", "0.1", "0.2") and not resolved.exists():
        fallback = posixpath.normpath(path)
        if fallback not in ("", ".", "..") and not fallback.startswith("../"):
            fallback_path = (root / fallback).resolve(strict=False)
            if fallback_path.is_relative_to(root) and fallback_path.exists():
                candidate = fallback
    return candidate


def path_field_references(metadata: dict[str, Any]) -> list[str]:
    """Return OKF-defined path/URI values, accepting singleton source entries."""
    refs: list[str] = []
    for key in ("resource", "superseded_by", "computation"):
        value = metadata.get(key)
        if isinstance(value, str) and value.strip():
            refs.append(value.strip())
    sources = metadata.get("sources")
    if isinstance(sources, dict):
        sources = [sources]
    if isinstance(sources, list):
        for source in sources:
            if isinstance(source, dict) and isinstance(source.get("resource"), str):
                refs.append(source["resource"].strip())
    for key in ("executor", "attester"):
        contract = metadata.get(key)
        if isinstance(contract, dict) and isinstance(contract.get("resource"), str):
            refs.append(contract["resource"].strip())
    return [ref for ref in refs if ref]


def _computation_section_has_code(body: str) -> bool:
    """Find the first fenced block in a Computation section at any ATX level."""
    lines = body.splitlines()
    section_start = None
    section_level = 0
    for index, line in enumerate(lines):
        heading = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if not heading:
            continue
        level, title = len(heading.group(1)), heading.group(2).strip()
        if section_start is not None and level <= section_level:
            return _has_fenced_code(lines[section_start:index])
        if title.casefold() == "computation" and section_start is None:
            section_start, section_level = index + 1, level
    if section_start is not None:
        return _has_fenced_code(lines[section_start:])
    return False


def _has_fenced_code(lines: list[str]) -> bool:
    fence_char = None
    fence_size = 0
    code_lines: list[str] = []
    for line in lines:
        if fence_char is None:
            opener = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
            if opener is None:
                continue
            marker = opener.group(1)
            # CommonMark disallows backticks in a backtick fence's info string.
            if marker[0] == "`" and "`" in opener.group(2):
                continue
            fence_char, fence_size = marker[0], len(marker)
            code_lines = []
            continue
        closer = re.match(r"^ {0,3}(`{3,}|~{3,})[ \t]*$", line)
        if closer and closer.group(1)[0] == fence_char and len(closer.group(1)) >= fence_size:
            if any(code_line.strip() for code_line in code_lines):
                return True
            fence_char = None
            fence_size = 0
            code_lines = []
            continue
        code_lines.append(line)
    return False


def _assess_computation(metadata: dict[str, Any], body: str, bundle_root, source_path: str) -> dict[str, Any]:
    if metadata.get("type") != "Attested Computation":
        return {}
    runtime = isinstance(metadata.get("runtime"), str) and bool(metadata["runtime"].strip())
    attester = metadata.get("attester")
    has_attester = isinstance(attester, dict) and isinstance(attester.get("resource"), str) and bool(attester["resource"].strip())
    computation = metadata.get("computation")
    if isinstance(computation, str) and computation.strip():
        computation_path = resolve_bundle_reference(
            computation, source_path, bundle_root=bundle_root, allow_legacy_fallback=True,
        )
        candidate = (Path(bundle_root) / computation_path).resolve() if bundle_root and computation_path else None
        has_computation = bool(candidate and candidate.is_relative_to(Path(bundle_root).resolve()) and candidate.is_file())
        method = "file"
    elif computation in (None, "", []):
        has_computation = _computation_section_has_code(body)
        method = "inline" if has_computation else None
    else:
        has_computation = False
        method = None
    ready = runtime and has_attester and has_computation
    reasons = []
    if not runtime:
        reasons.append("runtime is missing")
    if not has_attester:
        reasons.append("attester.resource is missing")
    if not has_computation:
        reasons.append("computation file or fenced block is missing")
    return {
        "attestation_readiness": "contract-complete" if ready else "incomplete",
        "attestation_executed": False,
        "computation_method": method,
        "attestation_readiness_reasons": reasons,
    }


def build_bundle_index_frontmatter(title: str, description: str = "") -> str:
    """Build current bundle metadata for a newly created wiki index."""
    metadata = {"okf_version": OKF_VERSION, "title": title}
    if description:
        metadata["description"] = description
    serialized = yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True).rstrip()
    return f"---\n{serialized}\n---"


@lru_cache(maxsize=1024)
def _parse_timestamp_string(value: str) -> datetime | None:
    """Parse the bounded set of RFC 3339 timestamp strings used by a wiki."""
    if _RFC3339_DATE_RE.fullmatch(value):
        try:
            return datetime.combine(date.fromisoformat(value), time.min, timezone.utc)
        except ValueError:
            return None
    if not _RFC3339_DATETIME_RE.fullmatch(value):
        return None
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def _parse_timestamp(value: Any) -> datetime | None:
    """Return a timezone-aware timestamp for OKF RFC 3339 values."""
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            return None
        return value
    if isinstance(value, date):
        return datetime.combine(value, time.min, timezone.utc)
    if isinstance(value, str):
        return _parse_timestamp_string(value)
    return None


def _is_iso8601(value: Any) -> bool:
    return _parse_timestamp(value) is not None


def is_valid_actor(value: Any) -> bool:
    """Return whether an actor uses a producer/version or scheme:id form."""
    if not isinstance(value, str):
        return False
    actor = value.strip()
    if not actor:
        return False
    if ":" in actor:
        scheme, identifier = actor.split(":", 1)
        return bool(scheme and identifier.strip() and not any(char.isspace() for char in scheme))
    if "/" in actor:
        producer, version = actor.split("/", 1)
        return bool(producer and version and not any(char.isspace() for char in actor))
    return False


def assess_concept(
    text: str,
    *,
    now: datetime | None = None,
    bundle_root=None,
    wiki: str | None = None,
    source_path: str = "",
) -> dict[str, Any]:
    """Calculate OKF v0.3 trust and lifecycle signals without rejecting data.

    Unknown producer fields and lifecycle values remain untouched. Malformed
    timestamps are explicitly reported and never interpreted as fresh.
    """
    try:
        post = load_okf_frontmatter(text)
    except Exception:
        return {"trust_tier": "unverified", "current": False, "stale": None,
                "status": None, "current_status": False, "superseded_by": None,
                "malformed_stale_after": False, "trust_reason": "no_valid_verification_events",
                "current_verifications": 0, "valid_verifications": 0,
                "outdated_sources": [], "source_dates": []}
    metadata = post.metadata if isinstance(post.metadata, dict) else {}
    generated = metadata.get("generated")
    generated_at = _parse_timestamp(generated.get("at")) if isinstance(generated, dict) else None
    verifications = metadata.get("verified")
    if isinstance(verifications, dict):
        verifications = [verifications]
    raw_verifications = verifications
    if not isinstance(verifications, list):
        verifications = []

    current_verifiers: list[str] = []
    valid_verification_count = 0
    for event in verifications:
        if not isinstance(event, dict):
            continue
        event_at = _parse_timestamp(event.get("at"))
        actor = event.get("by")
        if event_at is None or not is_valid_actor(actor):
            continue
        valid_verification_count += 1
        # OKF considers all valid events current only when `generated` is
        # absent. A present but malformed generated record cannot establish
        # that older verification applies to the current content.
        if "generated" not in metadata or (
            generated_at is not None and event_at >= generated_at
        ):
            current_verifiers.append(actor)
    if any(actor.startswith("human:") for actor in current_verifiers):
        trust_tier = "human-reviewed"
    elif current_verifiers:
        trust_tier = "machine-confirmed"
    else:
        trust_tier = "unverified"

    if current_verifiers:
        trust_reason = "current_human_verification" if trust_tier == "human-reviewed" else "current_machine_verification"
    elif not raw_verifications:
        trust_reason = "no_verification_events"
    elif valid_verification_count == 0:
        trust_reason = "no_valid_verification_events"
    elif "generated" in metadata and generated_at is None:
        trust_reason = "invalid_generation_timestamp"
    else:
        trust_reason = "verification_predates_generation"

    status_value = metadata.get("status")
    status = status_value if isinstance(status_value, str) and status_value else (
        "stable" if status_value in (None, "", []) else str(status_value)
    )
    current = status == "stable"
    stale_value = metadata.get("stale_after")
    if stale_value in ("", []):
        stale_value = None
    stale_at = _parse_timestamp(stale_value)
    malformed_stale = stale_value not in (None, "") and stale_at is None
    reference_time = now or datetime.now(UTC)
    if reference_time.tzinfo is None or reference_time.utcoffset() is None:
        reference_time = reference_time.replace(tzinfo=UTC)
    stale = True if malformed_stale else (reference_time >= stale_at if stale_at else False)
    superseded_by = metadata.get("superseded_by")
    assessment = {
        "trust_tier": trust_tier,
        "trust_reason": trust_reason,
        "current": current,
        "stale": stale,
        "status": status,
        "current_status": current,
        "superseded_by": superseded_by,
        "malformed_stale_after": malformed_stale,
        "current_verifications": len(current_verifiers),
        "valid_verifications": valid_verification_count,
        **_assess_computation(metadata, post.content, bundle_root, source_path),
    }
    raw_sources = metadata.get("sources")
    if isinstance(raw_sources, dict):
        raw_sources = [raw_sources]
    if isinstance(raw_sources, list):
        assessment["source_dates"] = [
            {
                "title": str(source.get("title") or source.get("resource") or "Source"),
                "last_modified": (
                    source["last_modified"].isoformat()
                    if isinstance(source.get("last_modified"), (date, datetime))
                    else str(source.get("last_modified"))
                ),
            }
            for source in raw_sources
            if isinstance(source, dict) and source.get("last_modified") not in (None, "", [])
        ]
    else:
        assessment["source_dates"] = []
    if bundle_root:
        try:
            from services.source_freshness import find_outdated_sources
            assessment["outdated_sources"] = find_outdated_sources(
                wiki or Path(bundle_root).name,
                source_path.removesuffix(".md"),
                text,
            )
        except Exception:
            # A freshness advisory must never make the concept itself unreadable.
            assessment["outdated_sources"] = []
    else:
        assessment["outdated_sources"] = []
    return assessment


def validate_concept(text: str) -> list[str]:
    """Return OKF v0.3 validation diagnostics without rejecting extensions."""
    has_frontmatter, parsed_metadata, parse_error = _frontmatter(text)
    if parse_error:
        return [f"invalid YAML frontmatter: {parse_error}"]
    if not has_frontmatter or parsed_metadata is None:
        return ["missing required frontmatter field: type"]
    post = parsed_metadata

    errors: list[str] = []
    concept_type = post.get("type")
    if not isinstance(concept_type, str) or not concept_type.strip():
        errors.append("missing required frontmatter field: type")

    tags = post.get("tags")
    if tags in (None, "", []):
        tags = None
    if isinstance(tags, str):
        tags = [tags]
    if tags not in (None, "", []) and (
        not isinstance(tags, list)
        or any(not isinstance(tag, str) or not tag.strip() for tag in tags)
    ):
        errors.append("tags must be a list of non-empty strings")

    def valid_usage_window(value: Any) -> bool:
        if not isinstance(value, dict):
            return False
        start = _parse_timestamp(value.get("from"))
        end = _parse_timestamp(value.get("to"))
        return start is not None and end is not None and start <= end

    generated = post.get("generated")
    if generated is not None and (
        not isinstance(generated, dict)
        or not is_valid_actor(generated.get("by"))
        or not _is_iso8601(generated.get("at"))
    ):
        errors.append("generated requires by and an ISO 8601 at")

    verified = post.get("verified")
    if verified in (None, "", []):
        verified = None
    if isinstance(verified, dict):
        verified = [verified]
    if verified is not None:
        if not isinstance(verified, list):
            errors.append("verified must be a mapping or list of mappings")
        else:
            for item in verified:
                if not isinstance(item, dict) or not is_valid_actor(item.get("by")) or not _is_iso8601(item.get("at")):
                    errors.append("each verified entry requires by and an ISO 8601 at")

    sources = post.get("sources")
    if sources in (None, "", []):
        sources = None
    if isinstance(sources, dict):
        sources = [sources]
    if sources is not None:
        if not isinstance(sources, list):
            errors.append("sources must be a list")
        else:
            for item in sources:
                if not isinstance(item, dict) or not isinstance(item.get("resource"), str) or not item["resource"].strip():
                    errors.append("each sources entry requires resource")
                    continue
                if item.get("id") is not None and (
                    not isinstance(item.get("id"), str) or not item["id"].strip()
                ):
                    errors.append("sources[].id must be a non-empty string")
                if item.get("title") is not None and not isinstance(item.get("title"), str):
                    errors.append("sources[].title must be a string")
                if item.get("author") is not None and not is_valid_actor(item.get("author")):
                    errors.append("sources[].author must use a valid OKF actor form")
                if item.get("usage_count") is not None and (
                    isinstance(item.get("usage_count"), bool)
                    or not isinstance(item.get("usage_count"), int)
                    or item["usage_count"] < 0
                ):
                    errors.append("sources[].usage_count must be a non-negative integer")
                if item.get("last_modified") is not None and not _is_iso8601(item["last_modified"]):
                    errors.append("sources[].last_modified must be an ISO 8601 datetime")
                if item.get("usage_window") is not None and not valid_usage_window(item["usage_window"]):
                    errors.append("sources[].usage_window requires ordered ISO 8601 from and to values")

    usage_window = post.get("usage_window")
    if usage_window not in (None, "", []) and not valid_usage_window(usage_window):
        errors.append("usage_window requires ordered ISO 8601 from and to values")

    stale_after = post.get("stale_after")
    if stale_after not in (None, "", []) and not _is_iso8601(stale_after):
        errors.append("stale_after must be an ISO 8601 datetime")

    if concept_type == "Attested Computation":
        if not isinstance(post.get("runtime"), str) or not post["runtime"].strip():
            errors.append("Attested Computation requires runtime")
        parameters = post.get("parameters")
        if parameters in (None, "", []):
            parameters = None
        if isinstance(parameters, dict):
            parameters = [parameters]
        if parameters is not None:
            if not isinstance(parameters, list):
                errors.append("parameters must be a list")
            else:
                for parameter in parameters:
                    if (
                        not isinstance(parameter, dict)
                        or not isinstance(parameter.get("name"), str)
                        or not parameter["name"].strip()
                        or not isinstance(parameter.get("type"), str)
                        or not parameter["type"].strip()
                        or ("required" in parameter and not isinstance(parameter.get("required"), bool))
                    ):
                        errors.append("each parameter requires non-empty name and type plus boolean required")
        computation = post.get("computation")
        if computation is not None and (not isinstance(computation, str) or not computation.strip()):
            errors.append("computation must be a non-empty path string")
        for field in ("executor", "attester"):
            contract = post.get(field)
            if contract is None:
                continue
            if not isinstance(contract, dict):
                errors.append(f"{field} must be a mapping")
                continue
            if not isinstance(contract.get("resource"), str) or not contract["resource"].strip():
                errors.append(f"{field}.resource must be a non-empty path string")
            if field == "executor" and contract.get("receipt") is not None and (
                not isinstance(contract["receipt"], list)
                or any(not isinstance(item, str) or not item.strip() for item in contract["receipt"])
            ):
                errors.append("executor.receipt must be a list of non-empty strings")

    return errors


def _frontmatter(text: str) -> tuple[bool, dict[str, Any] | None, str | None]:
    """Return whether frontmatter exists, its mapping, and a parse error."""
    if not re.match(r"\A---\r?\n", text):
        return False, None, None
    match = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", text, re.DOTALL)
    if match is None:
        return True, None, "opening delimiter has no closing delimiter"
    try:
        metadata = load_okf_yaml(match.group(1))
    except Exception as exc:
        return True, None, str(exc)
    if not isinstance(metadata, dict):
        return True, None, "frontmatter must contain a YAML mapping"
    return True, dict(metadata), None


def validate_index(text: str, *, is_bundle_root: bool = True) -> list[str]:
    """Validate reserved index rules and defined bundle metadata fields."""
    has_frontmatter, metadata, parse_error = _frontmatter(text)
    if parse_error:
        return [f"invalid YAML frontmatter: {parse_error}"]
    errors = []
    if has_frontmatter:
        if not is_bundle_root:
            errors.append("index.md below the bundle root must not contain frontmatter")
        elif metadata is None:
            errors.append("invalid YAML frontmatter")
        else:
            if metadata.get("type") not in (None, "", []):
                errors.append("bundle root index.md must not declare a concept type")
            # Bundle-root index metadata is extensible. Consumers should
            # attempt best-effort reading for unknown versions instead of
            # rejecting a bundle.
            for key in ("okf_version", "title", "description", "license"):
                value = metadata.get(key)
                if value in (None, "", []):
                    continue
                if not isinstance(value, str) or not value.strip():
                    errors.append(f"bundle index {key} must be a non-empty string when present")

    body = text
    if has_frontmatter:
        match = _OKFYAMLHandler.FM_BOUNDARY.match(text)
        body = text[match.end():] if match else ""
    # A heading-looking string inside a code sample is not an index section.
    from services.wiki import strip_markdown_code
    lines = strip_markdown_code(body, strip_inline=False).splitlines()
    has_section = any(re.match(r"^ {0,3}#{1,6}[ \t]+\S", line) for line in lines)
    if not has_section:
        has_section = any(
            line.strip()
            and index + 1 < len(lines)
            and re.match(r"^ {0,3}(?:={3,}|-{3,})[ \t]*$", lines[index + 1])
            for index, line in enumerate(lines)
        )
    if not has_section:
        errors.append("index.md body must contain at least one Markdown section heading")
    return errors


def update_bundle_metadata(wiki: str, updates: dict[str, Any]) -> dict[str, Any]:
    """Update declared OKF bundle-root fields while retaining extensions/body."""
    from core.config import wiki_path, _atomic_write
    from core.paths import is_safe_bundle_file

    allowed = {"okf_version", "title", "description", "license"}
    unknown = set(updates) - allowed
    if unknown:
        raise ValueError(f"Unsupported bundle metadata fields: {', '.join(sorted(unknown))}")
    root = wiki_path(wiki, create=False)
    index = root / "index.md"
    if not root.is_dir() or not index.is_file() or not is_safe_bundle_file(index, root):
        raise ValueError("Bundle-root index.md not found")
    original = index.read_text(encoding="utf-8")
    errors = validate_index(original, is_bundle_root=True)
    if errors:
        raise ValueError("Existing bundle index is invalid: " + "; ".join(errors))
    match = _OKFYAMLHandler.FM_BOUNDARY.match(original)
    if match:
        metadata = load_okf_yaml(match.group(1))
        body = original[match.end():]
    else:
        metadata, body = {}, original
    for key, value in updates.items():
        if value is None:
            metadata.pop(key, None)
        elif not isinstance(value, str) or not value.strip():
            raise ValueError(f"{key} must be a non-empty string or null")
        else:
            metadata[key] = value.strip()
    if "type" in metadata:
        raise ValueError("Bundle root index.md must not declare a concept type")
    serialized = yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True).rstrip()
    content = f"---\n{serialized}\n---{body}" if metadata else body
    errors = validate_index(content, is_bundle_root=True)
    if errors:
        raise ValueError("Updated bundle index is invalid: " + "; ".join(errors))
    _atomic_write(index, content)
    return metadata


def validate_log(text: str) -> list[str]:
    """Validate the reserved log-file rules from OKF v0.3."""
    has_frontmatter, _, parse_error = _frontmatter(text)
    if parse_error:
        return [f"invalid YAML frontmatter: {parse_error}"]
    if has_frontmatter:
        return ["log.md must not contain frontmatter"]

    headings = re.findall(r"(?m)^##\s+(.+?)\s*$", text)
    dates = [value for value in headings if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)]
    invalid = [value for value in headings if value not in dates]
    errors = []
    if text.strip() and not dates:
        errors.append("log entries must be grouped under ISO date headings")
    for value in dates:
        try:
            date.fromisoformat(value)
        except ValueError:
            invalid.append(value)
    if invalid:
        errors.append("log date headings must use YYYY-MM-DD")
    if dates != sorted(dates, reverse=True):
        errors.append("log date headings must be newest first")
    return errors


def normalize_concept(text: str) -> str:
    """Validate and return a lossless OKF document.

    Unknown fields and the Markdown body are intentionally untouched.
    """
    errors = validate_concept(text)
    if errors:
        raise ValueError("; ".join(errors))
    return text


_KNOWN_OKF_CORE_KEYS = frozenset({
    "okf", "type", "title", "id", "created", "updated", "tags", "sources", "aliases", "summary",
})


def summarize_okf_compliance(meta: dict[str, Any]) -> dict[str, Any]:
    """Inspect OKF v0.3 metadata without mutating or stripping producer extensions."""
    okf_ver = str(meta.get("okf") or "").strip()
    concept_type = str(meta.get("type") or "").strip()
    sources = meta.get("sources")
    has_sources = isinstance(sources, list) and len(sources) > 0
    extensions = sorted(str(k) for k in meta if k not in _KNOWN_OKF_CORE_KEYS)
    return {
        "okf_version": okf_ver or None,
        "has_type": bool(concept_type),
        "has_sources": has_sources,
        "extension_keys": extensions,
        "compliant": bool(okf_ver and concept_type),
    }
