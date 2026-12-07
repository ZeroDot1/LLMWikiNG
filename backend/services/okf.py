"""Open Knowledge Format (OKF) v0.3 helpers.

The implementation deliberately validates only the structural contract from
the specification. Producer-defined frontmatter extensions are preserved.
"""

from datetime import date, datetime, time, timezone, UTC
from functools import lru_cache
import posixpath
import re
from typing import Any
from urllib.parse import unquote, urlsplit

import frontmatter
import yaml

OKF_VERSION = "0.3"
_RFC3339_DATETIME_RE = re.compile(
    r"\A\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})\Z"
)
_RFC3339_DATE_RE = re.compile(r"\A\d{4}-\d{2}-\d{2}\Z")


def resolve_bundle_reference(reference: str, source_path: str = "") -> str | None:
    """Resolve an OKF URI reference to a safe bundle-relative path."""
    if not isinstance(reference, str) or not reference:
        return None
    parsed = urlsplit(reference)
    if parsed.scheme or parsed.netloc:
        return None
    path = unquote(parsed.path)
    if not path:
        return None
    if path.startswith("/"):
        candidate = posixpath.normpath(path.lstrip("/"))
    else:
        candidate = posixpath.normpath(posixpath.join(posixpath.dirname(source_path), path))
    if candidate in ("", ".", "..") or candidate.startswith("../") or candidate.startswith("/"):
        return None
    return candidate


def build_bundle_index_frontmatter(title: str, description: str = "") -> str:
    """Build current bundle metadata for a newly created wiki index."""
    metadata = {"okf_version": OKF_VERSION, "title": title}
    if description:
        metadata["description"] = description
    serialized = yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True).rstrip()
    return f"---\n{serialized}\n---"


@lru_cache(maxsize=4096)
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


def assess_concept(text: str, *, now: datetime | None = None) -> dict[str, Any]:
    """Calculate OKF v0.3 trust and lifecycle signals without rejecting data.

    Unknown producer fields and lifecycle values remain untouched. Malformed
    timestamps are explicitly reported and never interpreted as fresh.
    """
    try:
        post = frontmatter.loads(text)
    except Exception:
        return {"trust_tier": "unverified", "current": False, "stale": None,
                "status": None, "current_status": False, "superseded_by": None,
                "malformed_stale_after": False}
    metadata = post.metadata if isinstance(post.metadata, dict) else {}
    generated = metadata.get("generated")
    generated_at = _parse_timestamp(generated.get("at")) if isinstance(generated, dict) else None
    verifications = metadata.get("verified")
    if isinstance(verifications, dict):
        verifications = [verifications]
    if not isinstance(verifications, list):
        verifications = []

    current_verifiers: list[str] = []
    for event in verifications:
        if not isinstance(event, dict):
            continue
        event_at = _parse_timestamp(event.get("at"))
        actor = event.get("by")
        if event_at is None or not isinstance(actor, str):
            continue
        if generated_at is None or event_at >= generated_at:
            current_verifiers.append(actor)
    if any(actor.startswith("human:") for actor in current_verifiers):
        trust_tier = "human-reviewed"
    elif current_verifiers:
        trust_tier = "machine-confirmed"
    else:
        trust_tier = "unverified"

    status_value = metadata.get("status")
    status = status_value if isinstance(status_value, str) else ("stable" if status_value is None else str(status_value))
    current = status == "stable"
    stale_value = metadata.get("stale_after")
    stale_at = _parse_timestamp(stale_value)
    malformed_stale = stale_value not in (None, "") and stale_at is None
    reference_time = now or datetime.now(UTC)
    if reference_time.tzinfo is None or reference_time.utcoffset() is None:
        reference_time = reference_time.replace(tzinfo=UTC)
    stale = True if malformed_stale else (reference_time >= stale_at if stale_at else False)
    superseded_by = metadata.get("superseded_by")
    return {
        "trust_tier": trust_tier,
        "current": current,
        "stale": stale,
        "status": status,
        "current_status": current,
        "superseded_by": superseded_by,
        "malformed_stale_after": malformed_stale,
        "current_verifications": len(current_verifiers),
    }


def validate_concept(text: str) -> list[str]:
    """Return OKF v0.3 validation diagnostics without rejecting extensions."""
    try:
        post = frontmatter.loads(text)
    except Exception as exc:
        return [f"invalid YAML frontmatter: {exc}"]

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

    def valid_actor(value: Any) -> bool:
        if not isinstance(value, str):
            return False
        actor = value.strip()
        return bool(
            re.fullmatch(r"[^\s/:]+/[^\s/]+", actor)
            or re.fullmatch(r"[^\s:]+:.+", actor)
        )

    def valid_usage_window(value: Any) -> bool:
        if not isinstance(value, dict):
            return False
        start = _parse_timestamp(value.get("from"))
        end = _parse_timestamp(value.get("to"))
        return start is not None and end is not None and start <= end

    generated = post.get("generated")
    if generated is not None and (
        not isinstance(generated, dict)
        or not valid_actor(generated.get("by"))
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
                if not isinstance(item, dict) or not valid_actor(item.get("by")) or not _is_iso8601(item.get("at")):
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
                if item.get("author") is not None and (
                    not isinstance(item.get("author"), str) or not item["author"].strip()
                ):
                    errors.append("sources[].author must be a non-empty string")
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

    if post.get("usage_window") is not None and not valid_usage_window(post["usage_window"]):
        errors.append("usage_window requires ordered ISO 8601 from and to values")

    if post.get("stale_after") is not None and not _is_iso8601(post["stale_after"]):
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
    if not re.match(r"\A---[ \t]*\r?\n", text):
        return False, None, None
    match = re.match(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", text, re.DOTALL)
    if match is None:
        return True, None, "opening delimiter has no closing delimiter"
    try:
        metadata = frontmatter.loads(f"---\n{match.group(1)}\n---\n").metadata
    except Exception as exc:
        return True, None, str(exc)
    if not isinstance(metadata, dict):
        return True, None, "frontmatter must contain a YAML mapping"
    return True, dict(metadata), None


def validate_index(text: str, *, is_bundle_root: bool = True) -> list[str]:
    """Validate reserved index rules while preserving bundle metadata."""
    has_frontmatter, metadata, parse_error = _frontmatter(text)
    if parse_error:
        return [f"invalid YAML frontmatter: {parse_error}"]
    if not has_frontmatter:
        return []
    if not is_bundle_root:
        return ["index.md below the bundle root must not contain frontmatter"]
    if metadata is None:
        return ["invalid YAML frontmatter"]
    # Bundle-root index metadata is extensible. Consumers should attempt
    # best-effort reading for unknown versions instead of rejecting a bundle.
    return []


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
    for value in dates:
        try:
            date.fromisoformat(value)
        except ValueError:
            invalid.append(value)
    if invalid:
        return ["log date headings must use YYYY-MM-DD"]
    if dates != sorted(dates, reverse=True):
        return ["log date headings must be newest first"]
    return []


def normalize_concept(text: str) -> str:
    """Validate and return a lossless OKF document.

    Unknown fields and the Markdown body are intentionally untouched.
    """
    errors = validate_concept(text)
    if errors:
        raise ValueError("; ".join(errors))
    return text
