# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Deterministic quote-grounding, unclear-exit, and date checks for claim spot-checks."""

from datetime import UTC, datetime
from pathlib import Path

from services.async_utils import run_blocking

VERDICTS = frozenset({"supported", "contradicted", "unclear"})
CONFIDENCE_THRESHOLD = 0.80


def _normalize_text(text: str) -> str:
    return " ".join(str(text or "").lower().split())


def verify_quote_in_raw(quote: str, raw_paths: list[Path]) -> bool:
    """Return True if normalized quote appears verbatim in any referenced raw file."""
    norm_quote = _normalize_text(quote)
    if not norm_quote:
        return False
    for path in raw_paths:
        if not path.is_file():
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if norm_quote in _normalize_text(content):
            return True
    return False


def validate_claim_date(date_str: str | None) -> dict:
    """Validate an ISO-8601 claim/source date deterministically (missing, invalid, future, ok)."""
    raw = str(date_str or "").strip()
    if not raw:
        return {"valid": False, "status": "missing", "parsed": None}
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return {"valid": False, "status": "invalid", "parsed": None}
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    if parsed > datetime.now(UTC):
        return {"valid": False, "status": "future", "parsed": parsed.date().isoformat()}
    return {"valid": True, "status": "ok", "parsed": parsed.date().isoformat()}


def evaluate_claim_spot_check(
    *,
    verdict: str,
    confidence: float | None = None,
    quote: str = "",
    raw_paths: list[Path] | None = None,
    claim_date: str | None = None,
    threshold: float = CONFIDENCE_THRESHOLD,
) -> dict:
    """Run deterministic quote-grounding, confidence, unclear-exit, and date checks."""
    v = str(verdict or "").strip().lower()
    if v not in VERDICTS:
        raise ValueError(f"verdict must be one of: {', '.join(sorted(VERDICTS))}")

    reasons: list[str] = []
    if v == "unclear":
        reasons.append("unclear_verdict")
    if confidence is not None:
        conf = float(confidence)
        if not 0.0 <= conf <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")
        if conf < threshold:
            reasons.append(f"low_confidence:{conf:.2f}<{threshold:.2f}")

    quote_grounded: bool | None = None
    if v in {"supported", "contradicted"} and quote.strip():
        quote_grounded = verify_quote_in_raw(quote, raw_paths or [])
        if not quote_grounded:
            reasons.append("quote_not_found_in_raw")

    date_check = validate_claim_date(claim_date) if claim_date is not None else None
    if date_check is not None and not date_check["valid"]:
        reasons.append(f"date_{date_check['status']}")

    return {
        "verdict": v,
        "confidence": confidence,
        "quote_grounded": quote_grounded,
        "date_check": date_check,
        "needs_review": bool(reasons),
        "review_reasons": reasons,
    }


async def evaluate_claim_spot_check_async(
    *,
    verdict: str,
    confidence: float | None = None,
    quote: str = "",
    raw_paths: list[Path] | None = None,
    claim_date: str | None = None,
    threshold: float = CONFIDENCE_THRESHOLD,
) -> dict:
    """Async/free-threaded wrapper offloading raw file I/O to worker threads."""
    return await run_blocking(
        evaluate_claim_spot_check,
        verdict=verdict,
        confidence=confidence,
        quote=quote,
        raw_paths=raw_paths,
        claim_date=claim_date,
        threshold=threshold,
    )
