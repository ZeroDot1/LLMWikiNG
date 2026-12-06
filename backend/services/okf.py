"""Open Knowledge Format (OKF) v0.2 helpers.

The implementation deliberately validates only the structural contract from
the specification. Producer-defined frontmatter extensions are preserved.
"""

from datetime import date, datetime
import re
from typing import Any

import frontmatter

OKF_VERSION = "0.2"
OKF_STATUSES = {"draft", "stable", "deprecated"}


def _is_iso8601(value: Any) -> bool:
    if isinstance(value, datetime):
        return value.tzinfo is not None
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def validate_concept(text: str) -> list[str]:
    """Return OKF v0.2 validation errors without rejecting extensions."""
    try:
        post = frontmatter.loads(text)
    except Exception as exc:
        return [f"invalid YAML frontmatter: {exc}"]

    errors: list[str] = []
    concept_type = post.get("type")
    if not isinstance(concept_type, str) or not concept_type.strip():
        errors.append("missing required frontmatter field: type")

    tags = post.get("tags")
    if tags is not None and (
        not isinstance(tags, list)
        or any(not isinstance(tag, str) or not tag.strip() for tag in tags)
    ):
        errors.append("tags must be a list of non-empty strings")

    status = post.get("status")
    if status is not None and (
        not isinstance(status, str) or status not in OKF_STATUSES
    ):
        errors.append("status must be draft, stable, or deprecated")

    def valid_actor(value: Any) -> bool:
        if not isinstance(value, str):
            return False
        actor = value.strip()
        return bool(
            re.fullmatch(r"[^\s/:]+/[^\s/]+", actor)
            or re.fullmatch(r"human:.+", actor)
            or re.fullmatch(r"process:.+", actor)
        )

    def valid_usage_window(value: Any) -> bool:
        return (
            isinstance(value, dict)
            and _is_iso8601(value.get("from"))
            and _is_iso8601(value.get("to"))
            and datetime.fromisoformat(str(value["from"]).replace("Z", "+00:00"))
            <= datetime.fromisoformat(str(value["to"]).replace("Z", "+00:00"))
        )

    generated = post.get("generated")
    if generated is not None and (
        not isinstance(generated, dict)
        or not valid_actor(generated.get("by"))
        or not _is_iso8601(generated.get("at"))
    ):
        errors.append("generated requires by and an ISO 8601 at")

    verified = post.get("verified")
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
                        or not isinstance(parameter.get("required"), bool)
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
    """Validate the reserved index-file rules from OKF v0.2."""
    has_frontmatter, metadata, parse_error = _frontmatter(text)
    if parse_error:
        return [f"invalid YAML frontmatter: {parse_error}"]
    if not has_frontmatter:
        return []
    if not is_bundle_root:
        return ["index.md below the bundle root must not contain frontmatter"]
    if metadata is None:
        return ["invalid YAML frontmatter"]
    unknown = set(metadata) - {"okf_version"}
    errors = []
    if unknown:
        errors.append("bundle-root index frontmatter may only contain okf_version")
    if "okf_version" in metadata and str(metadata["okf_version"]) != OKF_VERSION:
        errors.append(f"okf_version must be {OKF_VERSION}")
    return errors


def validate_log(text: str) -> list[str]:
    """Validate the reserved log-file rules from OKF v0.2."""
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
