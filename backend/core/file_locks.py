# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bounded per-path locks for in-process file transactions."""

from contextlib import contextmanager
from pathlib import Path
import threading

_PATH_LOCKS = tuple(threading.RLock() for _ in range(257))


@contextmanager
def lock_path(path: Path):
    """Serialize concurrent mutations of the same resolved path.

    A fixed stripe table avoids an unbounded lock registry as wikis and pages
    grow. Hash collisions only add conservative serialization.
    """
    key = str(path.resolve(strict=False))
    lock = _PATH_LOCKS[hash(key) % len(_PATH_LOCKS)]
    with lock:
        yield
