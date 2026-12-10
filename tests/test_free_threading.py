# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Startup contract for the mandatory GIL-disabled runtime."""

import pytest

from main import require_free_threaded_runtime


def test_application_accepts_free_threaded_runtime():
    require_free_threaded_runtime(gil_disabled=1, gil_enabled=False)


@pytest.mark.parametrize(
    ("gil_disabled", "gil_enabled"),
    [(0, False), (1, True)],
)
def test_application_rejects_runtime_without_gil_disabled_mode(gil_disabled, gil_enabled):
    with pytest.raises(RuntimeError, match="requires"):
        require_free_threaded_runtime(gil_disabled=gil_disabled, gil_enabled=gil_enabled)
