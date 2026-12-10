# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Simple IP-based Rate Limiter for Login/Auth.
"""

import time
import threading

_failures: dict[str, list[float]] = {}
_failures_lock = threading.Lock()
WINDOW = 300      # 5 Minuten
MAX_ATTEMPTS = 8  # Max. 8 Fehlversuche pro Fenster


def is_rate_limited(ip: str) -> bool:
    now = time.time()
    with _failures_lock:
        hits = [t for t in _failures.get(ip, ()) if now - t < WINDOW]
        if hits:
            _failures[ip] = hits
        else:
            _failures.pop(ip, None)
        return len(hits) >= MAX_ATTEMPTS


def record_failure(ip: str) -> None:
    now = time.time()
    with _failures_lock:
        hits = [t for t in _failures.get(ip, ()) if now - t < WINDOW]
        hits.append(now)
        _failures[ip] = hits


def clear_failures(ip: str) -> None:
    with _failures_lock:
        _failures.pop(ip, None)
