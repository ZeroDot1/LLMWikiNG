"""Open Knowledge Format (OKF) v0.2 helpers.

The implementation deliberately validates only the structural contract from
the specification. Producer-defined frontmatter extensions are preserved.
"""

from datetime import datetime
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
    if status is not None and status not in OKF_STATUSES:
        errors.append("status must be draft, stable, or deprecated")

    def valid_actor(value: Any) -> bool:
        return isinstance(value, str) and bool(value.strip())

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
                if item.get("id") is not None and not valid_actor(item.get("id")):
                    errors.append("sources[].id must be a non-empty string")
                if item.get("title") is not None and not isinstance(item.get("title"), str):
                    errors.append("sources[].title must be a string")
                if item.get("author") is not None and not valid_actor(item.get("author")):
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
                        or not valid_actor(parameter.get("name"))
                        or not valid_actor(parameter.get("type"))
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


def normalize_concept(text: str) -> str:
    """Validate and return a lossless OKF document.

    Unknown fields and the Markdown body are intentionally untouched.
    """
    errors = validate_concept(text)
    if errors:
        raise ValueError("; ".join(errors))
    return text
